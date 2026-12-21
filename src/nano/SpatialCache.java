package nano;

import java.util.ArrayList;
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
        private record Entry(long revision,Entity[] entities){}
        private final IdentityHashMap<Members,Entry> table=new IdentityHashMap<>();
        long hits,misses,bypasses;
        void clear(){table.clear();}
        Entity[] candidates(Members section,int size){
            if(size>MAX_SIZE){bypasses++;return null;}
            Entry entry=table.get(section);
            long revision=section.jepaRevision();
            if(entry!=null && entry.revision==revision){hits++;return entry.entities;}
            if(entry==null && table.size()>=LIMIT){bypasses++;return null;}
            misses++;
            Entity[] entities=new Entity[size];
            int count=0;
            for(Object member:section.jepaMembers()){
                if(member instanceof LivingEntity || member instanceof ItemEntity)
                    entities[count++]=(Entity)member;
            }
            table.put(section,new Entry(revision,entities));
            return entities;
        }
    }

    private final Entries entries=new Entries();
    private final boolean verify;
    private boolean disabled;
    private long queries,checked,mismatches,fallbacks;

    private SpatialCache(boolean verify){this.verify=verify;}
    static SpatialCache configured(){
        return switch(System.getProperty("jepa.spatialCache","off")){
            case "on" -> new SpatialCache(false);
            case "verify" -> new SpatialCache(true);
            default -> null;
        };
    }
    void clear(){entries.clear();}

    List<Entity> query(ServerLevel level,LivingEntity actor,AABB area,Vision.Bounds bounds){
        if(disabled || !(((World)level).jepaGetter() instanceof SectionAccess access)){
            fallbacks++;
            return level.getEntities(actor,area,bounds);
        }
        queries++;
        List<Entity> result=new ArrayList<>();
        // Vanilla owns section traversal, ordering, large-body margins and chunk visibility.
        access.jepaSections().forEachAccessibleNonEmptySection(area,section->{
            Entity[] members=entries.candidates((Members)section,section.size());
            if(members==null){
                return section.getEntities(area,e->{
                    if(e!=actor && bounds.test(e))result.add(e);
                    return Continuation.CONTINUE;
                });
            }
            for(Entity e:members){
                if(e==null)break;
                if(e==actor)continue;
                var box=e.getBoundingBox();
                if(box.intersects(area) && bounds.overlaps(box))result.add(e);
            }
            return Continuation.CONTINUE;
        });
        if(verify){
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
        return " spatial="+(disabled?"disabled":verify?"verify":"on")+" spatial_queries="+queries+
            " section_hits="+entries.hits+" section_misses="+entries.misses+" section_bypass="+entries.bypasses+
            " spatial_checked="+checked+" spatial_mismatch="+mismatches+" spatial_fallback="+fallbacks;
    }
}
