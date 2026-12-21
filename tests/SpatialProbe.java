package nano;

import java.util.List;
import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerLifecycleEvents;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.level.entity.EntitySection;
import net.minecraft.world.level.entity.Visibility;

// Separate test mod. Real section mixins, detached entities, no world mutations.
public final class SpatialProbe implements DedicatedServerModInitializer {
    private static void check(boolean condition){
        if(!condition)throw new AssertionError("Spatial cache invariant failed");
    }
    private static SpatialCache.Entries.Entry read(SpatialCache.Entries cache,EntitySection<Entity> section){
        return cache.candidates((SpatialCache.Members)section,section.size());
    }

    public void onInitializeServer(){
        ServerLifecycleEvents.SERVER_STARTED.register(server->{
            var cache=new SpatialCache.Entries();
            var a=new EntitySection<>(Entity.class,Visibility.TRACKED);
            var b=new EntitySection<>(Entity.class,Visibility.TRACKED);
            var cow=EntityTypes.COW.create(server.overworld(),EntitySpawnReason.COMMAND);
            var wolf=EntityTypes.WOLF.create(server.overworld(),EntitySpawnReason.COMMAND);
            var item=EntityTypes.ITEM.create(server.overworld(),EntitySpawnReason.COMMAND);
            check(cow!=null && wolf!=null && item!=null);
            a.add(cow);
            b.add(wolf);
            var first=read(cache,a);
            check(first.count==1 && first.entities[0]==cow && read(cache,a)==first && read(cache,b).entities[0]==wolf);
            cow.setPos(3,190,7);
            check(read(cache,a).entities[0].getBoundingBox().contains(3,190.1,7));
            cow.setInvisible(true);
            check(read(cache,a).entities[0].isInvisible());
            // Replacing an entity without changing section size must invalidate the entry.
            check(a.remove(cow));
            a.add(item);
            check(read(cache,a).entities[0]==item);
            b.add(cow);
            var moved=read(cache,b);
            check(moved.count==2 && moved.entities[0]==wolf && moved.entities[1]==cow);
            check(b.remove(wolf));
            check(read(cache,b)==moved && moved.count==1 && moved.entities[0]==cow);
            check(moved.entities[1]==null && cache.grows==2);
            check(!SpatialCache.sameOrder(List.of(cow,wolf),List.of(wolf,cow)));
            cache.clear();
            check(first.count==0 && moved.count==0);
            check(first.entities[0]==null && moved.entities[0]==null);
            long misses=cache.misses;
            // A different section may occupy the same slot on the next tick.
            var reused=read(cache,b);
            check(reused==first && reused.count==1 && reused.entities[0]==cow);
            check(cache.misses==misses+1 && cache.grows==2);
            var large=new EntitySection<>(Entity.class,Visibility.TRACKED);
            for(int i=0;i<SpatialCache.Entries.MAX_SIZE;i++)
                large.add(EntityTypes.ITEM.create(server.overworld(),EntitySpawnReason.COMMAND));
            var expanded=read(cache,large);
            check(expanded.count==SpatialCache.Entries.MAX_SIZE && expanded.entities.length==expanded.count);
            check(cache.grows==3);
            cache.clear();
            for(Entity e:expanded.entities)check(e==null);
            check(read(cache,b)==first && read(cache,large)==expanded && cache.grows==3);
            cache.clear();
            for(int i=0;i<SpatialCache.Entries.LIMIT;i++)
                check(read(cache,new EntitySection<>(Entity.class,Visibility.TRACKED))!=null);
            check(read(cache,a)==null);
            cache.clear();
            check(read(cache,a)!=null);
            check(cache.candidates((SpatialCache.Members)a,SpatialCache.Entries.MAX_SIZE+1)==null);
            check(cache.bypasses==2);
            System.out.println("JEPA spatial probe passed");
        });
    }
}
