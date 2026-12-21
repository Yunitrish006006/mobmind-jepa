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
    private static Entity[] read(SpatialCache.Entries cache,EntitySection<Entity> section){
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
            Entity[] first=read(cache,a);
            check(first[0]==cow && read(cache,a)==first && read(cache,b)[0]==wolf);
            cow.setPos(3,190,7);
            check(read(cache,a)[0].getBoundingBox().contains(3,190.1,7));
            cow.setInvisible(true);
            check(read(cache,a)[0].isInvisible());
            // Replacing an entity without changing section size must invalidate the entry.
            check(a.remove(cow));
            a.add(item);
            check(read(cache,a)[0]==item);
            b.add(cow);
            Entity[] moved=read(cache,b);
            check(moved[0]==wolf && moved[1]==cow);
            check(!SpatialCache.sameOrder(List.of(cow,wolf),List.of(wolf,cow)));
            cache.clear();
            check(read(cache,b)!=moved);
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
