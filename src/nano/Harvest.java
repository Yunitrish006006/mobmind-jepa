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
        // A dropped item can rest inside the outline of a harvested crop.
        // Test physical obstructions for items, edible outlines for plants.
        // For a solid food block below our feet the visible surface is the
        // top face. A ray to the buried center hits the floor in front of it.
        if(block!=null && block.getY()<mob.getBlockY() && mob.level().getBlockState(block).isSolidRender())
            point=point.add(0,.499,0);
        var hit=mob.level().clip(new ClipContext(mob.getEyePosition(),point,
            block==null?ClipContext.Block.COLLIDER:ClipContext.Block.OUTLINE,ClipContext.Fluid.NONE,mob));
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
                if(d<limit && visible(mob,item.getBoundingBox().getCenter(),null)){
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
    Vec3 target(){return drop==null?Vec3.atCenterOf(block):drop.getBoundingBox().getCenter();}
    boolean close(Mob mob){return close(mob,target());}
    private boolean close(Mob mob,Vec3 point){
        // A camel can reach a cactus without walking into its collision box.
        return mob.distanceToSqr(point)<=(mob.getType()==net.minecraft.world.entity.EntityTypes.CAMEL?5.76:2.25);
    }
    boolean valid(ServerLevel level,Mob mob,Species kind){
        var point=target();
        return (drop==null?level.isLoaded(block) && Pasture.available(level,block,kind,level.getBlockState(block)):
            drop.level()==level && edible(drop,kind)) && mob.distanceToSqr(point)<=36 && visible(mob,point,block);
    }
    int debit(ServerLevel level,Mob mob,Species kind,int hunger){
        // Revalidate after movement. consume() already checks both the
        // actual plant and the shared stock, including concurrent last bites.
        if(hunger<=0)return 0;
        if(drop==null){
            if(!level.isLoaded(block))return 0;
        }else if(drop.level()!=level || !edible(drop,kind))return 0;
        var point=target();
        if(!close(mob,point) || !visible(mob,point,block))return 0;
        if(drop==null)return Pasture.consume(level,block,kind,Math.min(hunger,180));
        var stack=drop.getItem().copy();
        stack.shrink(1);
        if(stack.isEmpty())drop.discard();
        else drop.setItem(stack);
        return Math.min(hunger,3000);
    }
}
