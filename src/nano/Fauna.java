package nano;

import java.util.Arrays;
import nano.Goals.Goal;
import nano.mixin.BeeAccess;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.*;
import net.minecraft.world.entity.animal.Animal;
import net.minecraft.world.entity.animal.axolotl.Axolotl;
import net.minecraft.world.entity.animal.bee.Bee;
import net.minecraft.world.entity.animal.frog.Frog;
import net.minecraft.world.entity.animal.rabbit.Rabbit;
import net.minecraft.world.entity.animal.sheep.Sheep;
import net.minecraft.world.entity.animal.wolf.Wolf;
import net.minecraft.world.entity.monster.zombie.Zombie;
import net.minecraft.world.entity.monster.zombie.ZombieVillager;
import net.minecraft.world.level.block.entity.BeehiveBlockEntity;
import net.minecraft.world.phys.Vec3;

// The ecology and vanilla controllers alternate ownership of serverAiStep.
// A borrowed tick runs navigation and controls once. Native ticks retain the
// species' own goals (riding, taming, hunting, home, pregnancy, conversion).
final class Fauna {
    private final Brain b;
    private final Species kind;
    private final Mob mob;
    private Harvest meal;
    private LivingEntity target;
    private int next,attackAt,hopAt,searchAt,visits,predictions;
    private boolean control;
    private BlockPos hive,heat;
    private String source="none";

    Fauna(Brain brain){
        b=brain;mob=b.bot;kind=b.species;
    }
    boolean controlling(){return control;}
    void atePrey(){source="prey";}
    LivingEntity quarry(){return control && b.goal==Goal.PURSUE?target:null;}
    String info(){
        return " source_id="+kind.source+" controller="+(control?"ecology":"vanilla")
            +" last_meal="+source+" visits="+visits+" forecasts="+predictions
            +" pregnant="+Nests.pregnant(mob)+Land.info(mob)
            +(mob instanceof Bee bee?" nectar="+bee.hasNectar()+" hive="+bee.hasHive():"")
            +(mob instanceof Sheep sheep?" sheared="+sheep.isSheared():"")
            +(mob instanceof TamableAnimal pet?" tamed="+pet.isTame()+" sitting="+pet.isInSittingPose():"")
            +(mob instanceof ZombieVillager villager?" curing="+villager.isConverting():"");
    }
    private boolean nativeTask(){
        return mob.isVehicle() || mob.isPassenger() || mob.isSleeping()
            || mob instanceof TamableAnimal pet && pet.isTame()
            || mob instanceof Animal animal && animal.isInLove()
            || mob instanceof Axolotl ax && ax.isPlayingDead()
            || mob instanceof Zombie || Nests.pregnant(mob)
            || mob instanceof Bee bee && (bee.isAngry() || bee.hasStung())
            || Aquatic.nativeTask(mob) || Land.nativeTask(mob) || Nether.nativeTask(mob)
            || !mob.fireImmune() && (mob.isOnFire() || mob.isInLava()) || mob.getAirSupply()<=0
            || (kind.move==Species.Move.WATER && !mob.isInWater())
            || (mob.isInWater() && !kind.water());
    }
    boolean eligible(){
        if(nativeTask() || !kind.pairs() || !Land.eligible(mob))return false;
        if(mob instanceof Bee bee){
            var level=(ServerLevel)bee.level();
            return hive!=null && level.isLoaded(hive) && hive.closerToCenterThan(mob.position(),8)
                && level.getBlockEntity(hive) instanceof BeehiveBlockEntity home && !home.isFull();
        }
        return true;
    }
    boolean prey(LivingEntity other){
        if(!kind.hunts(other.getType()) || kind==Species.PIGLIN && (mob.isBaby() || other.isBaby()))return false;
        if(mob instanceof TamableAnimal pet && pet.isTame())return false;
        if(mob instanceof ZombieVillager v && v.isConverting())return false;
        return kind!=Species.FROG || Frog.canEat(other);
    }
    private boolean danger(LivingEntity other){
        if(!kind.fears(other.getType()) || other instanceof Wolf w && w.isTame())return false;
        if(kind==Species.HOGLIN && other.isBaby())return false;
        if(kind==Species.MAGMA_CUBE && !Frog.canEat(mob))return false;
        return kind!=Species.TURTLE || mob.isBaby() && !mob.isInWater();
    }
    private LivingEntity nearby(ServerLevel level,boolean hunting){
        LivingEntity best=null;
        double distance=64;
        for(var e:level.getEntitiesOfClass(LivingEntity.class,mob.getBoundingBox().inflate(8),other->
            other!=mob && other.isAlive() && !other.isInvisible() && !other.isSpectator()
            && (hunting?prey(other):danger(other)))){
            double d=mob.distanceToSqr(e);
            if(d<distance && mob.hasLineOfSight(e)){
                best=e;distance=d;
            }
        }
        return best;
    }

    void release(){
        if(control){
            mob.getNavigation().stop();
            mob.setZza(0);mob.setXxa(0);mob.setJumping(false);
            control=false;
        }
        meal=null;target=null;b.cancelCourt();
    }
    private void own(){
        if(control)return;
        ((Managed)mob).jepaStopGoals();
        mob.getNavigation().stop();
        control=true;
    }
    void hop(){
        if(mob instanceof Rabbit rabbit && mob.onGround() && mob.tickCount>=hopAt){
            rabbit.startJumping();hopAt=mob.tickCount+9;b.jumps++;
        }
    }
    private void step(Vec3 point){
        if(point!=null){
            mob.getLookControl().setLookAt(point.x,point.y,point.z);
            if(mob.getNavigation().isDone()){
                if(kind!=Species.GOAT && kind!=Species.CAMEL)
                    mob.getMoveControl().setWantedPosition(point.x,point.y,point.z,1);
            }
            else mob.getNavigation().tick();
            hop();
        }else{
            mob.getNavigation().stop();
            mob.setZza(0);mob.setXxa(0);
        }
        Nether.steer(mob,point);
        mob.getMoveControl().tick();
        mob.getJumpControl().tick();
        mob.getLookControl().tick();
        Aquatic.swim(mob,point);
    }
    private void plan(Nano owner,Actor actor,Vec3 point){
        // Rank short escape headings by risk. Keep actual path selection
        // with the native navigator so flyers and swimmers retain their limits.
        var model=owner.model();
        if(model==null || !model.scored || !Vision.read((ServerLevel)mob.level(),mob,actor.obs,kind,b.sight))return;
        Planner.Input input=owner.input;
        System.arraycopy(actor.obs,0,input.obs,0,128);
        input.count=3;input.depth=kind.depth;input.reflex=0;input.yaw=mob.getYRot();
        input.curiosity=b.mind.curiosity();input.aversion=b.mind.aversion();
        float heading=(float)Math.toDegrees(Math.atan2(mob.getX()-point.x,point.z-mob.getZ()));
        for(int i=0;i<3;i++){
            float[] a=input.actions[i];
            Arrays.fill(a,0);
            float yaw=heading+(i==0?0:i==1?35:-35);
            a[0]=1;a[6]=1;a[7]=(float)Math.IEEEremainder(yaw-input.yaw,360)/180;
            Brain.facing(a,yaw);
            input.bases[i]=i==0?.03:0;
        }
        long start=System.nanoTime();
        int chosen=owner.planner.choose(model,input);
        owner.infer.add(System.nanoTime()-start);predictions++;
        b.bestRisk=owner.planner.risk;
        if(chosen!=0){
            b.changed++;
            escape=mob.position().add(point.subtract(mob.position()).yRot(chosen==1?-.61f:.61f));
        }
    }
    private Vec3 escape,remembered;
    void forgetRoute(){
        if(remembered!=null){release();remembered=null;}
        next=0;
    }
    private Vec3 recall(ServerLevel level){
        var history=b.history;
        if(history==null)return null;
        // Only contradict after Harvest and prey checks failed locally. A
        // hidden or unloaded destination is never evidence of an empty site.
        var old=history.checkSite();
        if(old!=null){
            BlockPos p=new BlockPos(old.x(),old.y(),old.z());
            if(p.distToCenterSqr(mob.position())>6.25 || !level.isLoaded(p)
                || !Harvest.visible(mob,Vec3.atCenterOf(p),p))old=null;
        }
        var site=history.recall(level,old);
        if(site==null)return null;
        BlockPos pos=new BlockPos(site.x(),site.y(),site.z());
        if(!level.isLoaded(pos))return null;
        Vec3 point=Vec3.atBottomCenterOf(pos);
        if(history.hasDanger()){
            float yaw=(float)Math.toDegrees(Math.atan2(mob.getX()-point.x,point.z-mob.getZ()));
            float angle=history.detour(level.dimension().identifier().toString(),
                    level.getServer().overworld().getGameTime(),yaw,null);
            if(yaw!=angle){
                Vec3 via=mob.position().add(Vec3.directionFromRotation(0,angle).scale(3));
                return level.isLoaded(BlockPos.containing(via))?via:null;
            }
        }
        return point;
    }

    private void locateHive(ServerLevel level,Bee bee){
        BlockPos pos=bee.getHivePos();
        if(pos!=null && level.isLoaded(pos) && level.getBlockEntity(pos) instanceof BeehiveBlockEntity home && !home.isFull()){
            hive=pos;return;
        }
        hive=null;
        if(mob.tickCount<searchAt)return;
        searchAt=mob.tickCount+80;
        for(var where:BlockPos.withinManhattan(mob.blockPosition(),6)){
            if(level.isLoaded(where) && level.getBlockState(where).hasBlockEntity()
                && level.getBlockEntity(where) instanceof BeehiveBlockEntity home && !home.isFull()){
                hive=where.immutable();bee.setHivePos(hive);return;
            }
        }
    }
    private void decide(Nano owner,Actor actor,ServerLevel level){
        b.decisions++;
        b.bestRisk=0;
        var goals=b.goals;
        boolean hungry=kind.diet!=Species.Diet.NONE && goals.wantsFood(b.needs);
        var threat=kind.hasThreats()?nearby(level,false):null;
        boolean flee=threat!=null || mob.tickCount<b.panicUntil;
        if(threat!=null)b.memory.put(Memory.DANGER,threat.getX(),threat.getZ(),mob.tickCount);
        if(mob instanceof Bee bee)locateHive(level,bee);
        boolean available=hungry && !flee && !(mob instanceof Bee bee && bee.hasNectar());
        if(!available)meal=null;
        else if(meal==null || !meal.valid(level,mob,kind))meal=Harvest.find(level,mob,kind);
        target=available && meal==null && kind.predator()
            ?nearby(level,true):null;
        b.seen=threat!=null?EntityType.getKey(threat.getType()).getPath():
            target==null?"none":EntityType.getKey(target.getType()).getPath();
        goals.choose(b.needs,flee,kind.feedingHabitat(mob),target!=null,false,0,
            meal!=null,meal!=null && meal.close(mob),b.mind.social(),b.mind.curiosity());
        if(!flee){
            FamilyCare.compete(owner,level,b,goals);
            owner.ecology.compete(owner,level,b,goals);
        }
        if(!flee && kind==Species.MAGMA_CUBE && (heat=Nether.heat(mob))!=null)goals.offer(Goal.RETURN,100);
        if(!flee && mob instanceof Bee bee && bee.hasNectar() && hive!=null && b.pair==null)
            goals.offer(Goal.RETURN,100);
        if(b.company!=null)b.company.decide(owner,level,b,threat);
        b.goal=goals.best;
        if(b.goal!=Goal.COURT)b.cancelCourt();
        remembered=null;
        if(b.history!=null){
            b.history.decided(level,threat!=null,b.goal==Goal.PURSUE,b.goal==Goal.EAT);
            if(b.goal==Goal.SEARCH && available && target==null && meal==null)
                remembered=recall(level);
            else b.history.interrupt();
        }
        if(Migration.ENABLED)b.exploreHabitat(owner,level,remembered==null && available);
        if(b.goal==Goal.FLEE){
            Vec3 away=threat==null?mob.getLookAngle():mob.position().subtract(threat.position());
            if(threat==null && b.company!=null && b.company.escape()!=null)away=b.company.escape();
            escape=mob.position().add(away.multiply(1,0,1).normalize().scale(5));
            if(b.history!=null && threat!=null){
                var refuge=b.history.refuge(level,away.x,away.z);
                if(refuge!=null){
                    Vec3 delta=new Vec3(refuge.x()+.5-mob.getX(),0,refuge.z()+.5-mob.getZ());
                    escape=mob.position().add(delta.normalize().scale(5));
                }
            }
            plan(owner,actor,escape);
            if(kind.move==Species.Move.WATER)escape=Aquatic.wetEscape(mob,escape);
        }
        if(remembered!=null || b.travel!=null || b.goal==Goal.GROUP || b.goal==Goal.FLEE || b.goal==Goal.FORAGE || b.goal==Goal.PURSUE || b.goal==Goal.RETURN){
            own();
            Vec3 goal=destination();
            mob.getNavigation().moveTo(goal.x,goal.y,goal.z,b.goal==Goal.FLEE?1.3:1);
        }
    }
    private Vec3 destination(){
        return switch(b.goal){
            case SEARCH -> b.travel!=null?b.travel:remembered;
            case GROUP -> b.company.point();
            case FLEE -> escape;
            case PURSUE -> target.position();
            case RETURN -> Vec3.atCenterOf(kind==Species.MAGMA_CUBE?heat:hive);
            case FORAGE -> meal.target();
            default -> null;
        };
    }
    private void eat(Nano owner,ServerLevel level){
        if(meal==null || !kind.feedingHabitat(mob)){
            next=0;return;
        }
        int taken=meal.debit(level,mob,kind,b.needs.hunger());
        if(taken<=0){meal=null;next=0;return;}
        b.nourish(owner,taken);
        b.setNeeds(new Needs(b.needs.hunger()-taken,b.needs.fatigue()));
        if(b.history!=null)b.history.ate(level,meal.block()!=null?meal.block():mob.blockPosition());
        source=meal.drop()==null?"block":"item";
        b.eatTicks++;
        if(mob instanceof Sheep sheep && sheep.isSheared())sheep.ate();
        if(mob instanceof Bee bee && b.needs.hunger()<1800){
            ((BeeAccess)bee).jepaNectar(true);
            visits++;next=0;
        }
        if(meal.drop()!=null || b.needs.hunger()<1800)next=0;
    }
    private void hunt(ServerLevel level){
        if(target==null || !target.isAlive() || target.level()!=level || !prey(target) || !mob.hasLineOfSight(target)){
            next=0;return;
        }
        if(!(mob instanceof Frog?mob.distanceToSqr(target)<=4:mob.isWithinMeleeAttackRange(target))){
            step(target.position());return;
        }
        step(null);
        if(mob.tickCount<attackAt || !mob.canAttack(target))return;
        attackAt=mob.tickCount+20;
        if(mob instanceof Frog frog)frog.setTongueTarget(target);
        mob.swingForAttack(net.minecraft.world.InteractionHand.MAIN_HAND);
        int before=b.bites;
        b.strike(level,target);
        if(mob instanceof Frog frog){
            frog.eraseTongueTarget();
            if(b.bites>before)frog.playEatingSound();
        }
        next=0;
    }
    boolean tick(Nano owner,Actor actor){
        var level=(ServerLevel)mob.level();
        b.sensePain();
        if(b.digestAt>0)Meal.finish(b,level);
        if(kind.diet!=Species.Diet.NONE && (b.goal!=Goal.EAT || !control))
            b.setNeeds(b.needs.advance(1,kind.metabolism,kind.effort,b.goal==Goal.FLEE,b.goal==Goal.REST,false));
        if(mob instanceof ZombieVillager curing && curing.isConverting()){
            owner.scheduler.cancel(actor.ticket);
            own();mob.setTarget(null);step(null);
            b.goal=Goal.IDLE;b.motion="cure";next=0;
            return true;
        }
        if(nativeTask() || mob.getTarget()!=null && !prey(mob.getTarget())){
            if(b.history!=null)b.history.abandon();
            if(b.company!=null)b.company.reset();
            if(b.migration!=null)b.migration.cancel();
            b.travel=null;
            release();owner.scheduler.cancel(actor.ticket);
            b.goal=mob.getTarget()==null?Goal.IDLE:Goal.COMBAT;
            b.motion="native";next=0;
            return false;
        }
        boolean last=b.pair!=null && b.pair.finalCheck();
        if(mob.tickCount>=next || last || b.pair!=null && b.goal!=Goal.COURT || mob.tickCount<b.panicUntil && b.goal!=Goal.FLEE){
            if(!owner.scheduler.admit(actor.ticket,owner.profile()==Scheduler.Profile.FULL || last || b.urgent())){
                release();return false;
            }
            next=mob.tickCount+kind.interval;
            decide(owner,actor,level);
        }
        if(b.goal==Goal.SEARCH && b.travel!=null){
            if(mob.getNavigation().isDone())step(null);
            else step(b.travel);
            b.motion="migrate";
            return true;
        }
        if(b.goal==Goal.SEARCH && remembered!=null){
            // Remembered coordinates justify navigation only. Never walk
            // blindly past a failed path, and never debit via a remembered site.
            if(mob.getNavigation().isDone())step(null);
            else step(remembered);
            b.motion="recall";
            return true;
        }
        switch(b.goal){
            case TEND,REJOIN -> {
                if(b.care==null || owner.collecting()){next=0;release();return false;}
                own();b.care.drive(b);
            }
            case COURT -> {
                if(b.pair==null){next=0;release();return false;}
                own();b.pair.drive(b);
            }
            case EAT -> {
                own();
                if(meal!=null){
                    var point=meal.target();
                    mob.getLookControl().setLookAt(point.x,point.y,point.z);
                }
                step(null);
                eat(owner,level);
            }
            case REST -> {own();step(null);}
            case GROUP -> {
                own();
                if(mob.getNavigation().isDone() || mob.distanceToSqr(destination())<=4)step(null);
                else step(destination());
            }
            case FLEE,FORAGE -> {
                own();
                // A rabbit can land and jump again between two decisions.
                // Hold the last approach, then revalidate the meal on the ground.
                if(b.goal==Goal.FORAGE && (kind==Species.CAMEL || kind==Species.RABBIT) && meal.close(mob)){
                    step(null);
                    if(mob.onGround())next=0;
                }else step(destination());
            }
            case PURSUE -> {own();hunt(level);}
            case RETURN -> {
                own();
                if(mob instanceof Bee bee && hive.closerToCenterThan(mob.position(),1.6) && Harvest.visible(mob,Vec3.atCenterOf(hive),hive)
                    && level.getBlockEntity(hive) instanceof BeehiveBlockEntity home
                    && !home.isFull() && bee.hasNectar()){
                    home.addOccupant(bee);return true;
                }
                step(destination());
            }
            default -> {
                // Stop vanilla wandering from driving the camel straight into
                // the block it just ate from. Back out using a real path.
                var cactus=Land.cactus(mob);
                if(cactus==null){release();b.motion="native";return false;}
                own();
                var away=mob.position().subtract(Vec3.atCenterOf(cactus)).multiply(1,0,1).normalize();
                var safe=mob.position().add(away.scale(2));
                if(mob.getNavigation().isDone())
                    mob.getNavigation().moveTo(safe.x,safe.y,safe.z,.8);
                step(safe);
            }
        }
        b.motion=b.goal.name().toLowerCase(java.util.Locale.ROOT);
        return true;
    }
}
