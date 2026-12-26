package nano;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.function.Consumer;
import java.util.function.Predicate;
import nano.mixin.SectionAccess;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.core.SectionPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.AbortableIterationConsumer;
import net.minecraft.util.Continuation;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.animal.cow.Cow;
import net.minecraft.world.level.EntityGetter;
import net.minecraft.world.level.entity.EntityAccess;
import net.minecraft.world.level.entity.EntitySection;
import net.minecraft.world.level.entity.EntitySectionStorage;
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
        private final boolean classifyCows;
        Entries(){this(false);}
        Entries(boolean classifyCows){this.classifyCows=classifyCows;}
        static final class Entry {
            long revision;
            Entity[] entities;
            int count;
            boolean onlyCows;
            void visit(AABB area,Consumer<Entity> sink){
                for(int i=0;i<count;i++){
                    Entity e=entities[i];
                    if(e.getBoundingBox().intersects(area))sink.accept(e);
                }
            }
            void clear(){
                if(count>0)Arrays.fill(entities,0,count,null);
                count=0;
                onlyCows=false;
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
            boolean onlyCows=classifyCows && size>0;
            for(Object member:section.jepaMembers()){
                entry.entities[entry.count++]=(Entity)member;
                if(onlyCows && member.getClass()!=Cow.class)onlyCows=false;
            }
            entry.onlyCows=onlyCows && entry.count==size;
            entry.revision=revision;
            return entry;
        }
    }

    private static final boolean MEASURE=Boolean.getBoolean("jepa.spatialMetrics");
    private final Entries entries;
    final boolean baseOnly;
    private final boolean cowCollision;
    private long cowSkippedSections,cowCheckedSections,cowCheckedQueries,cowMismatches;
    private IdentityHashMap<Entity,Boolean> proposedOmissions;
    private String mode="off";
    private boolean disabled;
    private long vision,push,collision,indexed,checked,mismatches,fallbacks,cpuNs,allocated;

    SpatialCache(){this(false);}
    private SpatialCache(boolean baseOnly){
        this.baseOnly=baseOnly;
        cowCollision=baseOnly && "on".equals(System.getProperty("jepa.cowCollision")) && vanillaCows();
        entries=new Entries(cowCollision);
    }

    // 26.4's getEntityCollisions uses NO_SPECTATORS.and(actor::canCollideWith).
    // Entity.canCollideWith first asks the target's canBeCollidedWith, which
    // always returns false on Entity. Both cows must be exact vanilla classes.
    private static boolean vanillaCows(){
        try{
            var minecraft=FabricLoader.getInstance().getModContainer("minecraft").orElseThrow();
            return minecraft.getMetadata().getVersion().getFriendlyString().equals("26.4")
                && Cow.class.getMethod("canCollideWith",Entity.class).getDeclaringClass()==Entity.class
                && Cow.class.getMethod("canBeCollidedWith",Entity.class).getDeclaringClass()==Entity.class
                && Cow.class.getMethod("isSpectator").getDeclaringClass()==Entity.class;
        }catch(ReflectiveOperationException | RuntimeException | LinkageError error){
            return false;
        }
    }

    static SpatialCache configured(){
        var cache=new SpatialCache(inspectBase());
        String value=System.getProperty("jepa.spatialCache","auto");
        if(value.equals("auto") || value.equals("on") || value.equals("verify"))cache.select(value);
        return cache;
    }
    // A mod can replace the section traversal without changing section data.
    // Keep the explicit on / verify options for compatibility testing.
    private static boolean inspectBase(){
        try{
            var mods=FabricLoader.getInstance().getAllMods();
            return !mods.isEmpty() && mods.stream().allMatch(mod->
                FlatFloor.trustedRoot(mod.getContainingMod().orElse(mod).getMetadata().getId()));
        }catch(RuntimeException | LinkageError error){
            System.err.println("[JEPA] Cannot inspect spatial compatibility: "+error);
            return false;
        }
    }
    boolean select(String next){
        // A parity failure locks out the accelerated path for this server.
        if(disabled)return false;
        if(next.equals("auto") && !baseOnly)next="off";
        if(mode.equals(next))return true;
        clear();
        mode=next;
        entries.hits=entries.misses=entries.bypasses=entries.grows=0;
        vision=push=collision=indexed=checked=mismatches=fallbacks=cpuNs=allocated=0;
        cowSkippedSections=cowCheckedSections=cowCheckedQueries=cowMismatches=0;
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
            || (kind==Kind.VISION && cache.mode.equals("auto"))
            || cache.actor!=null || !(entity instanceof Mob mob) || mob.level()!=level
            || (kind!=Kind.VISION && mob.getType()!=EntityTypes.COW && mob.getType()!=EntityTypes.VILLAGER)
            || !Nano.managed(mob))return null;
        cache.actor=entity;
        cache.predicate=filter;
        cache.kind=kind;
        return cache;
    }

    public void end(){
        proposedOmissions=null;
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
            }else if(!scan(access,area,sink)){
                fallbacks++;
                original.call(getter,area,sink);
            }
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

    private boolean scan(SectionAccess access,AABB area,Consumer<Entity> sink){
        var storage=access.jepaSections();
        boolean omitCows=cowCollision && kind==Kind.COLLISION && actor.getClass()==Cow.class;
        if(kind!=Kind.VISION && visitSmall(storage,area,section->visit(section,area,sink,omitCows))){
            indexed++;
            return true;
        }
        if(mode.equals("auto"))return false;
        storage.forEachAccessibleNonEmptySection(area,section->visit(section,area,sink,false));
        return true;
    }

    private Continuation visit(EntitySection<Entity> section,AABB area,Consumer<Entity> sink,boolean omitCows){
        var members=entries.candidates((Members)section,section.size());
        if(members==null){
            return section.getEntities(area,e->{
                sink.accept(e);
                return Continuation.CONTINUE;
            });
        }
        if(omitCows && members.onlyCows){
            if(!mode.equals("verify")){
                cowSkippedSections++;
                return Continuation.CONTINUE;
            }
            observeOmissions(members,area,sink);
        }else members.visit(area,sink);
        return Continuation.CONTINUE;
    }

    // Still compare the complete raw candidate order. Track the exact
    // proposed omissions until Level's original predicate has run.
    void observeOmissions(Entries.Entry members,AABB area,Consumer<Entity> sink){
        cowCheckedSections++;
        if(proposedOmissions==null)proposedOmissions=new IdentityHashMap<>();
        members.visit(area,e->{proposedOmissions.put(e,Boolean.TRUE);sink.accept(e);});
    }

    // Never evaluate the predicate twice. A contradiction leaves the original
    // result intact and locks out all spatial shortcuts until server restart.
    public void checkCollisionResult(List<Entity> result){
        if(proposedOmissions==null || disabled)return;
        cowCheckedQueries++;
        for(Entity entity:result)if(proposedOmissions.containsKey(entity)){
            cowMismatches++;
            mismatch();
            return;
        }
    }

    // 26.4 EntitySectionStorage walks the sorted set of all sections in each
    // X column. For nearby boxes look up at most eight keys in the same order.
    // No section reference, visibility flag or bounding box is cached here.
    static <T extends EntityAccess> boolean visitSmall(EntitySectionStorage<T> storage,AABB area,
            AbortableIterationConsumer<EntitySection<T>> visit){
        int pad=EntitySectionStorage.CHONKY_ENTITY_SEARCH_GRACE;
        int x0=SectionPos.posToSectionCoord(area.minX-pad), x1=SectionPos.posToSectionCoord(area.maxX+pad);
        int z0=SectionPos.posToSectionCoord(area.minZ-pad), z1=SectionPos.posToSectionCoord(area.maxZ+pad);
        int y0=SectionPos.posToSectionCoord(area.minY-EntitySectionStorage.MAX_NON_CHONKY_ENTITY_SIZE);
        int y1=SectionPos.posToSectionCoord(area.maxY);
        if(x1-x0>1 || y1-y0>1 || z1-z0>1)return false;
        // Restrict to regular world coordinates. This also rejects non-finite
        // and overflowing inputs before any visit, and keeps packed keys unique.
        if(!(area.minX>=-30_000_000 && area.maxX<=30_000_000
            && area.minZ>=-30_000_000 && area.maxZ<=30_000_000
            && area.minY>=-8_000_000 && area.maxY<=8_000_000))return false;
        // Packed Z and Y sort as unsigned fields. For {-1,0}, zero comes first.
        for(int x=x0;x<=x1;x++){
            for(int zi=z0;zi<=z1;zi++){
                int z=z0<0 && z1>=0 ? -1-zi : zi;
                for(int yi=y0;yi<=y1;yi++){
                    int y=y0<0 && y1>=0 ? -1-yi : yi;
                    var section=storage.getSection(SectionPos.asLong(x,y,z));
                    if(section!=null && !section.isEmpty() && section.getStatus().isAccessible()
                        && visit.accept(section).shouldAbort())return true;
                }
            }
        }
        return true;
    }

    void verify(List<Entity> expected,List<Entity> actual){
        checked++;
        if(!sameOrder(expected,actual))mismatch();
    }

    private void mismatch(){
        mismatches++;
        disabled=true;
        clear();
        System.err.println("[JEPA] Spatial candidate mismatch, reverting to vanilla queries");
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
            " spatial_indexed="+indexed+" spatial_checked="+checked+" spatial_mismatch="+mismatches+" spatial_fallback="+fallbacks+
            " cow_collision="+(cowCollision && !disabled?"on":"off")+" cow_skipped_sections="+cowSkippedSections+
            " cow_checked_sections="+cowCheckedSections+" cow_checked_queries="+cowCheckedQueries+" cow_mismatch="+cowMismatches;
    }
}
