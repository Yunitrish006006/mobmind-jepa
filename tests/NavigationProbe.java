package nano;

import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerLifecycleEvents;
import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.level.block.Blocks;
import static nano.Goals.Goal.*;

// Disposable flat world only. The probe uses detached mobs on a separate pad.
public final class NavigationProbe implements DedicatedServerModInitializer {
    private static void check(boolean ok,String message){
        if(!ok)throw new AssertionError(message);
    }
    public void onInitializeServer(){
        ServerLifecycleEvents.SERVER_STARTED.register(server->{
            var level=server.overworld();
            var terrain=new Terrain();
            terrain.select(true);
            int x=-1,y=210,z=-2;
            for(int i=x-2;i<=x+2;i++)for(int k=z-1;k<=z+2;k++)
                level.setBlockAndUpdate(new BlockPos(i,y-1,k),Blocks.STONE.defaultBlockState());
            for(int h=0;h<2;h++)level.setBlockAndUpdate(new BlockPos(x,y+h,z+1),Blocks.STONE.defaultBlockState());
            var cow=EntityTypes.COW.create(level,EntitySpawnReason.COMMAND);
            var wolf=EntityTypes.WOLF.create(level,EntitySpawnReason.COMMAND);
            var steer=new LocalSteer();
            for(var mob:java.util.List.of(cow,wolf)){
                mob.setOnGround(true);
                mob.setPos(x+.5,y,z+1-mob.getBbWidth()/2);
                mob.setYRot(7);
                check(steer.tick(mob,terrain,RETURN,0,1,1),"expected safe lane");
                mob.getMoveControl().tick();
                check(mob.getMoveControl().getWantedX()>x+.5,"first lane");
                steer.restore(mob);
                check(mob.getYRot()==7,"intent lost after turning");
                check(!steer.tick(mob,terrain,GROUP,0,1,1) && !steer.active(),"changed goal");
                steer=new LocalSteer();
            }
            check(steer.tick(cow,terrain,RETURN,0,1,1),"warm cache");
            var floor=new BlockPos(x+1,y-1,z+1);
            level.setBlockAndUpdate(floor,Blocks.AIR.defaultBlockState());
            check(!steer.tick(cow,terrain,RETURN,0,1,1) && steer.needsPath(cow.tickCount),"floor removed within tick");
            steer=new LocalSteer();
            check(steer.tick(cow,terrain,RETURN,0,1,1)
                && cow.getMoveControl().getWantedX()<x+.5,"opposite side");
            var head=new BlockPos(x-1,y+1,z+1);
            level.setBlockAndUpdate(head,Blocks.OAK_SLAB.defaultBlockState());
            check(!steer.tick(cow,terrain,RETURN,0,1,1),"new low ceiling");
            steer=new LocalSteer();
            for(var block:java.util.List.of(Blocks.OAK_SLAB,Blocks.WATER,Blocks.POWDER_SNOW,Blocks.OAK_FENCE)){
                level.setBlockAndUpdate(head,block.defaultBlockState());
                check(!steer.tick(cow,terrain,RETURN,0,1,1),"unsupported block "+block);
            }
            level.setBlockAndUpdate(head,Blocks.AIR.defaultBlockState());
            cow.setPos(x+.1,y,z+1-cow.getBbWidth()/2);
            check(!steer.tick(cow,terrain,RETURN,0,1,1),"footprint crosses edge");
            cow.setPos(x+.5,y,z+1-cow.getBbWidth()/2);
            check(steer.tick(cow,terrain,RETURN,0,1,1),"clear lane");
            cow.tickCount+=60;
            check(!steer.tick(cow,terrain,RETURN,0,1,1) && steer.needsPath(cow.tickCount),"stalled route");
            check(!steer.needsPath(cow.tickCount+20),"unrelated later collision");
            steer.attemptedPath();
            check(!steer.needsPath(cow.tickCount),"vanilla retry");
            cow.setOnGround(false);
            check(!new LocalSteer().tick(cow,terrain,RETURN,0,1,1),"airborne");
            int far=100000;
            check(level.getChunkSource().getChunkNow(far,far)==null
                && !terrain.column(level,far<<4,y,far<<4,false)
                && level.getChunkSource().getChunkNow(far,far)==null,"unloaded chunk");
            System.out.println("JEPA navigation probe passed");
        });
    }
}
