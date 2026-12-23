package nano;

import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.Shapes;

// Exercise both sides of chunk seams and in-tick edits in the disposable arena.
final class FloorProbe {
    private static void checkSupport(ServerLevel world,Mob mob,FlatFloor test){
        var initial=mob.position();
        try{
            for(double x:new double[]{-16.5,-16.01,-16,-15.99,-.5,0,.01,.5,.99,16}){
                mob.setPos(x,190,.5);
                var box=mob.getBoundingBox();
                var feet=new AABB(box.minX,190-1e-6,box.minZ,box.maxX,190,box.maxZ);
                var expected=world.findSupportingBlock(mob,feet).orElseThrow();
                var predicted=test.support(mob,feet);
                if(x==Math.rint(x)?predicted!=null:!expected.equals(predicted))
                    throw new IllegalStateException("unexpected support at "+x);
                if(test.support(mob,feet.move(1,0,0))!=null)
                    throw new IllegalStateException("displaced support");
                var ground=mob.blockPosition().below();
                world.setBlockAndUpdate(ground,Blocks.AIR.defaultBlockState());
                if(test.support(mob,feet)!=null)throw new IllegalStateException("missed support edit");
                world.setBlockAndUpdate(ground,Blocks.STONE.defaultBlockState());
                if(predicted!=null && !expected.equals(test.support(mob,feet)))
                    throw new IllegalStateException("stale support");
            }
        }finally{
            mob.setPos(initial);
        }
    }

    static int check(ServerLevel world,Mob mob) {
        FlatFloor test=new FlatFloor();
        int checked=0;
        double[] shifts={-.5,-.212,-1e-7,0,1e-7,.186,.5};
        for(int x:new int[]{-32,-16,-1,0,15,16,32}){
            for(double fraction:new double[]{0,.05,.25,.5,.95}){
                for(double width:new double[]{.3,.6,.9}){
                    double height=width==.9?1.4:1.95;
                    double lo=x+fraction-width/2,hi=lo+width;
                    AABB box=new AABB(lo,190,lo,hi,190+height,hi);
                    for(double dx:shifts)for(double dz:shifts){
                        var motion=new Vec3(dx,-.0784,dz);
                        var expected=Entity.collideBoundingBox(mob,motion,box,world,List.of());
                        var actual=test.step(mob,motion,box,world,List.of());
                        if(!expected.equals(actual))throw new IllegalStateException("flat collision "+box+" "+expected+" vs "+actual);
                        checked++;
                    }
                }
            }
        }
        checkSupport(world,mob,test);
        var box=new AABB(-.95,190,-.95,-.05,191.95,-.05);
        var motion=new Vec3(.15,-.0784,0);
        var feet=new BlockPos(0,190,-1);
        for(var block:List.of(Blocks.STONE,Blocks.WATER,Blocks.OAK_SLAB,Blocks.COBWEB,Blocks.OAK_FENCE)){
            world.setBlockAndUpdate(feet,block.defaultBlockState());
            if(test.step(mob,motion,box,world,List.of())!=null)throw new IllegalStateException("missed "+block);
            world.setBlockAndUpdate(feet,Blocks.AIR.defaultBlockState());
            if(block!=Blocks.OAK_FENCE && test.step(mob,motion,box,world,List.of())==null)throw new IllegalStateException("stale "+block);
        }
        // Moving from +0.15 back to box ends in air, but the swept body
        // touches the edited cell. Repeat after editing the same tick.
        var swept=box.expandTowards(.15,0,0);
        for(var block:List.of(Blocks.WATER,Blocks.FIRE,Blocks.LAVA,Blocks.NETHER_PORTAL,
                Blocks.POWDER_SNOW,Blocks.TRIPWIRE,Blocks.COBWEB,Blocks.SHORT_GRASS)){
            world.setBlock(feet,block.defaultBlockState(),2);
            if(test.air(world,swept))throw new IllegalStateException("skipped "+block);
            world.setBlock(feet,Blocks.AIR.defaultBlockState(),2);
            if(!test.air(world,swept))throw new IllegalStateException("stale contact "+block);
        }
        var hole=feet.below();
        world.setBlockAndUpdate(hole,Blocks.AIR.defaultBlockState());
        if(test.step(mob,motion,box,world,List.of())!=null)throw new IllegalStateException("missed ledge");
        world.setBlockAndUpdate(hole,Blocks.STONE.defaultBlockState());
        if(test.step(mob,motion,box,world,List.of(Shapes.block()))!=null
            || test.step(mob,new Vec3(.1,.1,.1),box,world,List.of())!=null
            || test.step(mob,new Vec3(.1,-1,.1),box,world,List.of())!=null)
            throw new IllegalStateException("invalid step");
        return checked;
    }
}
