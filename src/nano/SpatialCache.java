package nano;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.function.Consumer;
import java.util.function.Predicate;
import nano.mixin.SectionAccess;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.Continuation;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.level.EntityGetter;
import net.minecraft.world.level.entity.LevelEntityGetter;
import net.minecraft.world.phys.AABB;

// Main thread only. Share membership, never positions, visibility, or ray hits.
public final class SpatialCache {
    public interface Members {
        long jepaRevision();
        Iterable<?> jepaMembers();
    }

    // Keys are actual section instances, not coordinates shared by different worlds.
    static final class Entries {
        static final int LIMIT=256, MAX_SIZE=128;
        static final class Entry {
            long revision;
            Entity[] entities;
            int count;
            void visit(AABB area,Consumer<Entity> sink){
                for(int i=0;i<count;i++){
                    Entity e=entities[i];
                    if(e.getBoundingBox().intersects(area))sink.accept(e);
                }
            }
            void clear(){
                if(count>0)Arrays.fill(entities,0,count,null);
                count=0;
            }
        }
        private final IdentityHashMap<Members,Entry> table=new IdentityHashMap<>();
        private final Entry[] slots=new Entry[LIMIT];
        long hits,misses,bypasses,grows;
        void clear(){
            // Slot order has no significance beyond this tick. Retain capacity
            // only, never the previous occupants or section keys.
            int used=table.size();
            if(used==0)return;
            for(int i=0;i<used;i++)slots[i].clear();
            table.clear();
        }
        Entry candidates(Members section,int size){
            if(size>MAX_SIZE){bypasses++;return null;}
            Entry entry=table.get(section);
            long revision=section.jepaRevision();
            if(entry!=null && entry.revision==revision){hits++;return entry;}
            if(entry==null){
                int slot=table.size();
                if(slot==LIMIT){bypasses++;return null;}
                entry=slots[slot];
                if(entry==null)slots[slot]=entry=new Entry();
                table.put(section,entry);
            }else entry.clear();
            misses++;
            if(entry.entities==null || entry.entities.length<size){
                int capacity=8;
                while(capacity<size)capacity*=2;
                entry.entities=new Entity[capacity];
                grows++;
            }
            // Keep the complete order, including vehicles and non-living bodies.
            for(Object member:section.jepaMembers())entry.entities[entry.count++]=(Entity)member;
            entry.revision=revision;
            return entry;
        }
    }

    private static final boolean MEASURE=Boolean.getBoolean("jepa.spatialMetrics");
    private final Entries entries=new Entries();
    private String mode="off";
    private boolean disabled;
    private long vision,push,collision,checked,mismatches,fallbacks,cpuNs,allocated;

    static SpatialCache configured(){
        var cache=new SpatialCache();
        String value=System.getProperty("jepa.spatialCache","off");
        if(value.equals("on") || value.equals("verify"))cache.select(value);
        return cache;
    }
    boolean select(String next){
        // A parity failure locks out the accelerated path for this server.
        if(disabled)return false;
        if(mode.equals(next))return true;
        clear();
        mode=next;
        entries.hits=entries.misses=entries.bypasses=entries.grows=0;
        vision=push=collision=checked=mismatches=fallbacks=cpuNs=allocated=0;
        return true;
    }
    void clear(){entries.clear();}

    public enum Kind { COLLISION, PUSH, VISION }
    // Scope the Level hook to one specific vanilla call. Nested queries (even
    // during a predicate) stay vanilla and cannot overwrite a live entry.
    private Entity actor;
    private Predicate<?> predicate;
    private Kind kind;
    private boolean scanning;

    public static SpatialCache begin(EntityGetter level,Entity entity,Predicate<?> filter,Kind kind){
        var cache=Nano.spatialQueries(level);
        if(cache==null || (!MEASURE && cache.mode.equals("off")) || cache.disabled
            || cache.actor!=null || !(entity instanceof Mob mob) || mob.level()!=level
            || (kind!=Kind.VISION && mob.getType()!=EntityTypes.COW && mob.getType()!=EntityTypes.VILLAGER)
            || !Nano.managed(mob))return null;
        cache.actor=entity;
        cache.predicate=filter;
        cache.kind=kind;
        return cache;
    }

    public void end(){
        actor=null;
        predicate=null;
        kind=null;
    }

    List<Entity> query(ServerLevel level,LivingEntity actor,AABB area,Vision.Bounds bounds){
        var cache=begin(level,actor,bounds,Kind.VISION);
        if(cache==null)return level.getEntities(actor,area,bounds);
        try{return level.getEntities(actor,area,bounds);}
        finally{cache.end();}
    }

    public boolean matches(EntityGetter level,Entity entity,Predicate<?> filter){
        return actor!=null && actor==entity && predicate==filter && actor.level()==level && !scanning;
    }

    // Only replace the broad phase. The original Level consumer handles self
    // exclusion and live collision/push/vision predicates, then Level appends
    // dragon parts and produces its normal result.
    public void nearby(LevelEntityGetter<Entity> getter,AABB area,Consumer<Entity> sink,Operation<Void> original){
        scanning=true;
        long cpu=MEASURE?Inference.Meter.cpuNow():0,bytes=MEASURE?Inference.Meter.allocated():0;
        try{
            switch(kind){
                case COLLISION -> collision++;
                case PUSH -> push++;
                case VISION -> vision++;
            }
            if(mode.equals("off") || disabled || !(getter instanceof SectionAccess access)){
                if(!mode.equals("off"))fallbacks++;
                original.call(getter,area,sink);
            }else if(mode.equals("verify")){
                List<Entity> expected=new ArrayList<>(),actual=new ArrayList<>();
                scan(access,area,expected::add);
                Consumer<Entity> observe=e->{actual.add(e);sink.accept(e);};
                original.call(getter,area,observe);
                verify(expected,actual);
            }else scan(access,area,sink);
        }finally{
            scanning=false;
            if(MEASURE){
                allocated=accumulate(allocated,bytes,Inference.Meter.allocated());
                cpuNs=accumulate(cpuNs,cpu,Inference.Meter.cpuNow());
            }
        }
    }

    private static long accumulate(long total,long start,long end){
        return total<0 || start<0 || end<start?-1:total+end-start;
    }

    private void scan(SectionAccess access,AABB area,Consumer<Entity> sink){
        // Vanilla owns section traversal, ordering, large-body margins and chunk visibility.
        access.jepaSections().forEachAccessibleNonEmptySection(area,section->{
            var members=entries.candidates((Members)section,section.size());
            if(members==null){
                return section.getEntities(area,e->{
                    sink.accept(e);
                    return Continuation.CONTINUE;
                });
            }
            members.visit(area,sink);
            return Continuation.CONTINUE;
        });
    }

    void verify(List<Entity> expected,List<Entity> actual){
        checked++;
        if(!sameOrder(expected,actual)){
            mismatches++;
            disabled=true;
            clear();
            System.err.println("[JEPA] Spatial candidate mismatch, reverting to vanilla queries");
        }
    }

    static boolean sameOrder(List<?> a,List<?> b){
        if(a.size()!=b.size())return false;
        for(int i=0;i<a.size();i++)if(a.get(i)!=b.get(i))return false;
        return true;
    }
    String stats(){
        String base=" spatial="+(disabled?"disabled":mode);
        if(MEASURE)base+=" spatial_cpu_ns="+cpuNs+" spatial_alloc_bytes="+allocated;
        if(!MEASURE && mode.equals("off"))return base;
        base+=" spatial_queries="+(vision+push+collision)+" spatial_vision="+vision+
            " spatial_push="+push+" spatial_collision="+collision;
        if(mode.equals("off"))return base;
        return base+" section_hits="+entries.hits+" section_misses="+entries.misses+
            " section_bypass="+entries.bypasses+" section_grows="+entries.grows+
            " spatial_checked="+checked+" spatial_mismatch="+mismatches+" spatial_fallback="+fallbacks;
    }
}
