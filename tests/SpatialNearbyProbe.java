package nano;

import java.util.ArrayList;
import java.util.List;
import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerLifecycleEvents;
import net.minecraft.util.Continuation;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.level.entity.EntitySection;
import net.minecraft.world.level.entity.Visibility;
import net.minecraft.world.phys.AABB;

// Run on the test server. All sections, entities and the mismatch cache are detached.
public final class SpatialNearbyProbe implements DedicatedServerModInitializer {
    private static void check(boolean ok){
        if(!ok)throw new AssertionError("Nearby section parity failed");
    }

    private static void compare(SpatialCache.Entries cache,EntitySection<Entity> section,AABB area,Entity... expected){
        var original=new ArrayList<Entity>();
        section.getEntities(area,e->{original.add(e);return Continuation.CONTINUE;});
        var result=new ArrayList<Entity>();
        var members=cache.candidates((SpatialCache.Members)section,section.size());
        members.visit(area,result::add);
        check(SpatialCache.sameOrder(result,original));
        check(SpatialCache.sameOrder(result,List.of(expected)));
    }

    public void onInitializeServer(){
        ServerLifecycleEvents.SERVER_STARTED.register(server->{
            var level=server.overworld();
            var cow=EntityTypes.COW.create(level,EntitySpawnReason.COMMAND);
            var boat=EntityTypes.OAK_BOAT.create(level,EntitySpawnReason.COMMAND);
            var cart=EntityTypes.MINECART.create(level,EntitySpawnReason.COMMAND);
            var item=EntityTypes.ITEM.create(level,EntitySpawnReason.COMMAND);
            var section=new EntitySection<>(Entity.class,Visibility.TRACKED);
            var cache=new SpatialCache.Entries();
            for(Entity e:List.of(boat,cow,cart,item)){
                e.setPos(3,190,7);
                section.add(e);
            }
            var box=new AABB(2,189,6,4,192,8);
            compare(cache,section,box,boat,cow,cart,item);
            cart.setPos(6,190,7);
            compare(cache,section,box,boat,cow,item);
            compare(cache,section,box.move(3,0,0),cart);
            check(cache.hits==2 && cache.misses==1);
            // A same-size reorder must invalidate membership even within a tick.
            check(section.remove(boat));
            section.add(boat);
            compare(cache,section,box,cow,item,boat);
            check(cache.misses==2);
            // Simulate a broken accelerator. This instance is independent of Nano.
            var fault=new SpatialCache();
            check(fault.select("verify"));
            fault.verify(List.of(boat,cow),List.of(cow,boat));
            check(fault.stats().contains("spatial=disabled") && fault.stats().contains("spatial_mismatch=1"));
            check(!fault.select("on") && !fault.select("verify"));
            System.out.println("JEPA spatial nearby probe passed");
        });
    }
}
