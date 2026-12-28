package nano;

import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.phys.*;

// A short-range search for a visible, reachable source. Targets are checked
// again before each debit. No chunk loads and no access to inventories.
record Harvest(BlockPos block,ItemEntity drop) {
    static boolean visible(Mob mob,Vec3 point,BlockPos block){
        var hit=mob.level().clip(new ClipContext(mob.getEyePosition(),point,
            ClipContext.Block.OUTLINE,ClipContext.Fluid.NONE,mob));
        return hit.getType()==HitResult.Type.MISS || hit.getBlockPos().equals(block);
    }
    private static boolean edible(ItemEntity item,Species kind){
        return item.isAlive() && !item.hasPickUpDelay() && item.getOwner()==null && kind.eats(item.getItem()) && !Nether.spent(item);
    }
    static Harvest find(ServerLevel level,Mob mob,Species kind){
        double limit=36;
        Harvest best=null;
        if(kind.eatsItems()){
            for(var item:level.getEntitiesOfClass(ItemEntity.class,mob.getBoundingBox().inflate(5),i->edible(i,kind))){
                double d=mob.distanceToSqr(item);
                if(d<limit && visible(mob,item.position(),null)){
                    best=new Harvest(null,item);
                    limit=d;
                }
            }
        }
        if(kind.grazes()){
            var center=mob.blockPosition();
            int vertical=kind.flies() || kind.water()?3:1;
            for(BlockPos pos:BlockPos.withinManhattan(center,5)){
                double d=pos.distToCenterSqr(mob.position());
                if(Math.abs(pos.getY()-center.getY())>vertical || d>=limit || !level.isLoaded(pos))continue;
                var state=level.getBlockState(pos);
                if(!Pasture.available(level,pos,kind,state) || !visible(mob,Vec3.atCenterOf(pos),pos))continue;
                best=new Harvest(pos.immutable(),null);
                limit=d;
                if(d<=.75)break;
            }
        }
        return best;
    }
    Vec3 target(){return drop==null?Vec3.atCenterOf(block):drop.position();}
    boolean close(Mob mob){
        // A camel can reach a cactus without walking into its collision box.
        return mob.distanceToSqr(target())<=(mob.getType()==net.minecraft.world.entity.EntityTypes.CAMEL?5.76:2.25);
    }
    boolean valid(ServerLevel level,Mob mob,Species kind){
        return (drop==null?level.isLoaded(block) && Pasture.available(level,block,kind,level.getBlockState(block)):
            drop.level()==level && edible(drop,kind)) && mob.distanceToSqr(target())<=36 && visible(mob,target(),block);
    }
    int debit(ServerLevel level,Species kind,int hunger,int ticks){
        if(drop==null)return Pasture.consume(level,block,kind,Math.min(hunger,ticks*180));
        if(hunger==0 || !edible(drop,kind))return 0;
        var stack=drop.getItem().copy();
        stack.shrink(1);
        if(stack.isEmpty())drop.discard();
        else drop.setItem(stack);
        return Math.min(hunger,3000);
    }
}
