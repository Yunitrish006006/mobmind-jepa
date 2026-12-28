package nano;

import nano.mixin.LandOcelot;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.animal.armadillo.Armadillo;
import net.minecraft.world.entity.animal.camel.Camel;
import net.minecraft.world.entity.animal.equine.AbstractHorse;
import net.minecraft.world.entity.animal.equine.Llama;
import net.minecraft.world.entity.animal.feline.Ocelot;
import net.minecraft.world.entity.animal.fox.Fox;
import net.minecraft.world.entity.animal.goat.Goat;
import net.minecraft.world.entity.animal.panda.Panda;
import net.minecraft.world.entity.animal.polarbear.PolarBear;
import net.minecraft.world.entity.animal.sniffer.Sniffer;
import net.minecraft.world.entity.animal.wolf.Wolf;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.entity.schedule.Activity;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.gamerules.GameRules;
import net.minecraft.world.phys.Vec3;

// Yield before taking the movement controls. A borrowed tick skips vanilla's
// sensors as well as its goals, so watch for the start of defensive behavior.
final class Land {
    static BlockPos cactus(Mob mob){
        if(!(mob instanceof Camel))return null;
        var area=mob.getBoundingBox().inflate(.75,0,.75);
        var low=BlockPos.containing(area.minX,area.minY,area.minZ);
        var high=BlockPos.containing(area.maxX,area.maxY,area.maxZ);
        for(var pos:BlockPos.betweenClosed(low,high))
            if(mob.level().isLoaded(pos) && mob.level().getBlockState(pos).is(Blocks.CACTUS))return pos.immutable();
        return null;
    }

    static boolean nativeTask(Mob mob){
        if(mob instanceof AbstractHorse horse){
            if(horse.isLeashed())return true;
            if(horse instanceof Camel c)return c.isCamelSitting() || c.isInPoseTransition() || c.isDashing();
            if(horse instanceof Llama l){
                if(l.inCaravan() || l.hasCaravanTail())return true;
                return !l.level().getEntitiesOfClass(LivingEntity.class,l.getBoundingBox().inflate(9,4,9),
                    other->other.isAlive() && (other instanceof Llama head && head!=l
                        && (head.isLeashed() || head.inCaravan()) && !head.hasCaravanTail()
                        || other instanceof Wolf w && !w.isTame() && l.distanceToSqr(w)<=16
                        && l.hasLineOfSight(w))).isEmpty();
            }
        }
        if(mob instanceof Goat g)return g.getBrain().isActive(Activity.RAM)
            || g.getBrain().isActive(Activity.LONG_JUMP);
        if(mob instanceof Panda p)return !p.canPerformAction();
        if(mob instanceof Armadillo a)return a.isScared()
            || !a.level().getEntitiesOfClass(LivingEntity.class,a.getBoundingBox().inflate(7,2,7),
                other->other.isAlive() && a.isScaredBy(other)).isEmpty();
        if(mob instanceof Sniffer s)return s.canPlayDiggingSound() || s.isTempted() || s.isPanicking();
        if(mob instanceof PolarBear bear && !bear.isBaby()){
            var area=bear.getBoundingBox().inflate(8,4,8);
            if(!bear.level().getEntitiesOfClass(Fox.class,area,
                fox->fox.isAlive() && bear.hasLineOfSight(fox)).isEmpty())return true;
            return bear.level().hasNearbyAlivePlayer(bear.getX(),bear.getY(),bear.getZ(),8)
                && !bear.level().getEntitiesOfClass(PolarBear.class,area,cub->cub.isAlive() && cub.isBaby()).isEmpty();
        }
        return mob instanceof Ocelot o && !((LandOcelot)o).jepaTrusting()
            && !o.level().getEntitiesOfClass(Player.class,o.getBoundingBox().inflate(16),
                p->p.isAlive() && !p.isSpectator() && !p.isCreative() && o.hasLineOfSight(p)).isEmpty();
    }

    static String info(Mob mob){
        if(mob instanceof Llama l)return " caravan="+l.inCaravan()+" tail="+l.hasCaravanTail();
        if(mob instanceof Armadillo a)return " curled="+a.isScared();
        if(mob instanceof Camel c)return " resting="+c.isCamelSitting();
        if(mob instanceof Ocelot o)return " trusting="+((LandOcelot)o).jepaTrusting();
        return "";
    }

    static boolean eligible(Mob mob){
        if(!(mob instanceof Panda))return true;
        // PandaBreedGoal accepts standing bamboo within seven blocks on
        // either horizontal axis and up to two blocks above the animal.
        var center=mob.blockPosition();
        for(var pos:BlockPos.betweenClosed(center.offset(-7,0,-7),center.offset(7,2,7)))
            if(mob.level().isLoaded(pos) && mob.level().getBlockState(pos).is(Blocks.BAMBOO))return true;
        return false;
    }

    static boolean lay(ServerLevel level,Brain a,Brain b){
        if(!Ecology.ENABLED || !(a.bot instanceof Sniffer) || !(b.bot instanceof Sniffer)
            || a.bot.level()!=level || b.bot.level()!=level || !level.getGameRules().get(GameRules.MOB_GRIEFING))
            return false;
        var egg=Blocks.SNIFFER_EGG.defaultBlockState();
        var center=a.bot.blockPosition();
        for(var pos:BlockPos.betweenClosed(center.offset(-2,0,-2),center.offset(2,0,2))){
            if(!level.isLoaded(pos) || !level.getWorldBorder().isWithinBounds(pos)
                || !level.isEmptyBlock(pos) || !level.getBlockState(pos.below()).isSolidRender()
                || !level.isUnobstructed(egg,pos,net.minecraft.world.phys.shapes.CollisionContext.empty())
                || !Harvest.visible(a.bot,Vec3.atCenterOf(pos),pos))continue;
            if(!level.setBlockAndUpdate(pos,egg) || !level.getBlockState(pos).is(Blocks.SNIFFER_EGG))continue;
            Nests.remember(a,b,false);
            Nests.placed(a.bot,pos,egg,true);
            return true;
        }
        return false;
    }
}
