package nano;

import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.animal.Animal;
import net.minecraft.world.entity.TamableAnimal;
import nano.Goals.Goal;

// Only known juveniles look for relatives. A single short contact on the
// parent lets it return to a lagging child without scanning every adult.
final class FamilyCare {
    private int relative=-1, validUntil, nextSearch, nextPath;
    private double distance;

    private static boolean eligible(Brain b){
        return b.bot instanceof Animal && b.species.pairs() && !b.species.water()
            && !b.species.flies() && b.species.move!=Species.Move.LAVA
            && !(b.bot instanceof TamableAnimal pet && pet.isTame());
    }

    private static boolean parent(Brain young,Brain adult){
        var family=young.mind.parents();
        return family!=null && young.bot.isBaby() && !adult.bot.isBaby()
            && young.species==adult.species && Nano.test(young.bot)==Nano.test(adult.bot)
            && (adult.mind.lineage().equals(family.a()) || adult.mind.lineage().equals(family.b()));
    }

    private static boolean available(Brain b){
        return b.bot.isAlive() && !b.bot.isRemoved() && !b.bot.isVehicle() && !b.bot.isPassenger()
            && !b.bot.isInWater() && !b.bot.isSleeping() && !b.urgent() && !b.navigating()
            && !b.goals.wantsFood(b.needs) && b.needs.fatigue()<7200 && b.pair==null;
    }

    private void remember(Brain self,Brain other,double d){
        if(relative!=other.bot.getId())nextPath=0;
        relative=other.bot.getId();
        validUntil=self.bot.tickCount+25;
        distance=d;
    }
    private void observe(Nano owner,ServerLevel level,Brain b){
        if(b.bot.tickCount<nextSearch)return;
        nextSearch=b.bot.tickCount+20;
        double best=144;
        Brain chosen=null;
        for(var candidate:level.getEntitiesOfClass(Animal.class,b.bot.getBoundingBox().inflate(12,4,12),
                m->!m.isBaby() && m.getType()==b.bot.getType() && m.isAlive() && !m.isInvisible())){
            Brain adult=owner.brain(candidate);
            if(adult==null || !parent(b,adult) || !eligible(adult))continue;
            double d=b.bot.distanceToSqr(candidate);
            if(d>=best || !b.bot.hasLineOfSight(candidate))continue;
            best=d;
            chosen=adult;
        }
        if(chosen==null){relative=-1;return;}
        remember(b,chosen,best);
        if(chosen.care==null)chosen.care=new FamilyCare();
        var contact=chosen.care;
        if(contact.relative==b.bot.getId() || chosen.bot.tickCount>contact.validUntil || best>contact.distance)
            contact.remember(chosen,b,best);
    }

    static void compete(Nano owner,ServerLevel level,Brain b,Goals goals){
        if(b.care==null && (b.mind.parents()==null || !b.bot.isBaby()))return;
        if(owner.collecting() || !available(b) || !eligible(b))return;
        if(b.bot.isBaby() && b.mind.parents()!=null){
            if(b.care==null)b.care=new FamilyCare();
            b.care.observe(owner,level,b);
        }
        if(b.care==null || b.care.relative<0 || b.bot.tickCount>b.care.validUntil)return;
        if(!(level.getEntity(b.care.relative) instanceof Animal other) || other.isInvisible())return;
        Brain mate=owner.brain(other);
        if(mate==null || !eligible(mate) || !(b.bot.isBaby()?parent(b,mate):parent(mate,b))
            || !other.isAlive() || !b.bot.hasLineOfSight(other))return;
        double d=b.bot.distanceToSqr(other);
        boolean young=b.bot.isBaby();
        if(d>144 || !young && (d<=25 || !available(mate)))return;
        if(young && d<=6.25 && goals.best!=Goal.FOLLOW_PARENT)return;
        b.care.distance=d;
        goals.offer(young?Goal.REJOIN:Goal.TEND,young?92:65);
    }

    void drive(Brain b){
        var mob=b.bot;
        var level=(ServerLevel)mob.level();
        var path=mob.getNavigation();
        if(!available(b) || mob.tickCount>validUntil || !(level.getEntity(relative) instanceof Animal other)
            || other.isBaby()==mob.isBaby() || other.isInvisible() || !other.isAlive()
            || other.distanceToSqr(mob)>144 || mob.tickCount%5==0 && !mob.hasLineOfSight(other)){
            relative=-1;
            path.stop();mob.setZza(0);mob.setXxa(0);return;
        }
        double d=mob.distanceToSqr(other);
        if(d<=(mob.isBaby()?4:9)){path.stop();mob.setZza(0);mob.setXxa(0);}
        else{
            if(mob.tickCount>=nextPath){
                path.moveTo(other,1.0);
                nextPath=mob.tickCount+10;
            }
            path.tick();
            if(b.fauna!=null)b.fauna.hop();
        }
        mob.getLookControl().setLookAt(other,30,30);
        mob.getMoveControl().tick();
        mob.getJumpControl().tick();
        mob.getLookControl().tick();
    }
    int id(){return relative;}
}
