package nano;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.IdentityHashMap;
import java.util.List;
import nano.mixin.SectionAccess;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.Continuation;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.level.entity.LevelEntityGetter;
import net.minecraft.world.phys.AABB;

// Main thread only. Share membership, never positions, visibility, or ray hits.
public final class SpatialCache {
    public interface World {
        LevelEntityGetter<Entity> jepaGetter();
    }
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
            for(Object member:section.jepaMembers()){
                if(member instanceof LivingEntity || member instanceof ItemEntity)
                    entry.entities[entry.count++]=(Entity)member;
            }
            entry.revision=revision;
            return entry;
        }
    }

    private static final boolean MEASURE=Boolean.getBoolean("jepa.spatialMetrics");
    private final Entries entries=new Entries();
    private String mode="off";
    private boolean disabled;
    private long queries,checked,mismatches,fallbacks,cpuNs,allocated;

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
        queries=checked=mismatches=fallbacks=cpuNs=allocated=0;
        return true;
    }
    void clear(){entries.clear();}

    List<Entity> query(ServerLevel level,LivingEntity actor,AABB area,Vision.Bounds bounds){
        if(!MEASURE && mode.equals("off"))return level.getEntities(actor,area,bounds);
        queries++;
        if(!MEASURE)return cached(level,actor,area,bounds);
        long cpu=Inference.Meter.cpuNow(),bytes=Inference.Meter.allocated();
        var result=mode.equals("off")?level.getEntities(actor,area,bounds):cached(level,actor,area,bounds);
        long endBytes=Inference.Meter.allocated(),endCpu=Inference.Meter.cpuNow();
        allocated=accumulate(allocated,bytes,endBytes);
        cpuNs=accumulate(cpuNs,cpu,endCpu);
        return result;
    }

    private static long accumulate(long total,long start,long end){
        return total<0 || start<0 || end<start?-1:total+end-start;
    }

    private List<Entity> cached(ServerLevel level,LivingEntity actor,AABB area,Vision.Bounds bounds){
        if(disabled || !(((World)level).jepaGetter() instanceof SectionAccess access)){
            fallbacks++;
            return level.getEntities(actor,area,bounds);
        }
        List<Entity> result=new ArrayList<>();
        // Vanilla owns section traversal, ordering, large-body margins and chunk visibility.
        access.jepaSections().forEachAccessibleNonEmptySection(area,section->{
            var members=entries.candidates((Members)section,section.size());
            if(members==null){
                return section.getEntities(area,e->{
                    if(e!=actor && bounds.test(e))result.add(e);
                    return Continuation.CONTINUE;
                });
            }
            for(int i=0;i<members.count;i++){
                Entity e=members.entities[i];
                if(e==actor)continue;
                var box=e.getBoundingBox();
                if(box.intersects(area) && bounds.overlaps(box))result.add(e);
            }
            return Continuation.CONTINUE;
        });
        if(mode.equals("verify")){
            var original=level.getEntities(actor,area,bounds);
            checked++;
            if(!sameOrder(original,result)){
                mismatches++;
                disabled=true;
                clear();
                System.err.println("[JEPA] Spatial candidate mismatch, reverting to vanilla queries");
            }
            return original;
        }
        return result;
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
        base+=" spatial_queries="+queries;
        if(mode.equals("off"))return base;
        return base+" section_hits="+entries.hits+" section_misses="+entries.misses+
            " section_bypass="+entries.bypasses+" section_grows="+entries.grows+
            " spatial_checked="+checked+" spatial_mismatch="+mismatches+" spatial_fallback="+fallbacks;
    }
}
