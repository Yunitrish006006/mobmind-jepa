package nano;

import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.*;
import net.minecraft.world.entity.ai.goal.*;
import net.minecraft.world.entity.ai.memory.MemoryModuleType;
import net.minecraft.world.entity.ambient.Bat;
import net.minecraft.world.entity.animal.Animal;
import net.minecraft.world.entity.animal.wolf.Wolf;
import net.minecraft.world.entity.monster.cubemob.Slime;
import net.minecraft.world.entity.monster.zombie.Zombie;
import net.minecraft.world.entity.npc.villager.Villager;
import nano.Goals.Goal;

// Borrow the mob's registered goals, never install a second selector or a second AI tick.
final class Skills {
    private final Mob mob;
    private final Managed nativeAI;
    private final Species species;
    private WrappedGoal current,candidate,legalBreed;
    private WolfChoice wolfChoice;
    private boolean choseMate,ambiguousBreed,modelPickedMate;
    private Goal task=Goal.IDLE;
    private int nextVillageCheck,nextRoost;
    private boolean village;
    private int nativeTicks,starts;

    Skills(Mob mob,Species species){
        this.mob=mob;this.species=species;
        nativeAI=(Managed)mob;
    }
    boolean active(){return task!=Goal.IDLE;}
    boolean resting(){return task==Goal.SIT || task==Goal.ROOST || mob.isSleeping();}
    private boolean fullTick(){return ((mob.tickCount+mob.getId())&1)==0 || mob.tickCount<=1;}

    // Native selectors supply owner retaliation and hostile mob targeting.
    // Manually spawned test mobs never join this target acquisition path.
    void targets(){
        if((species!=Species.SLIME && species!=Species.ZOMBIE && species!=Species.WOLF)
            || Nano.test(mob))return;
        if(fullTick())nativeAI.jepaTargets().tick();
        else nativeAI.jepaTargets().tickRunningGoals(false);
    }
    private boolean hasVillage(ServerLevel level,Villager v){
        var brain=v.getBrain();
        if(brain.hasMemoryValue(MemoryModuleType.HOME) || brain.hasMemoryValue(MemoryModuleType.JOB_SITE)
            || brain.hasMemoryValue(MemoryModuleType.POTENTIAL_JOB_SITE)
            || brain.hasMemoryValue(MemoryModuleType.MEETING_POINT))return true;
        if(v.tickCount>=nextVillageCheck){
            nextVillageCheck=v.tickCount+100;
            var pos=v.blockPosition();
            village=level.isVillage(pos) || (Nano.fastSearch()?Villages.nearby(level,pos):Villages.original(level,pos));
        }
        return village;
    }
    private boolean ceiling(ServerLevel level){
        var pos=mob.blockPosition().above();
        return level.getBlockState(pos).isRedstoneConductor(level,pos);
    }
    private static boolean combat(Goal g){return g==Goal.COMBAT || g==Goal.DEFEND || g==Goal.SWIM;}
    private void animalOrDoor(Goals goals){
        for(WrappedGoal w:nativeAI.jepaActions().getAvailableGoals()){
            var g=w.getGoal();
            Goal kind;
            int score;
            if(g instanceof BreedGoal){kind=Goal.BREED;score=145;}
            else if(g instanceof TemptGoal){kind=Goal.TEMPT;score=150;}
            else if(g instanceof FollowParentGoal){kind=Goal.FOLLOW_PARENT;score=82;}
            else if(g instanceof SitWhenOrderedToGoal){kind=Goal.SIT;score=185;}
            else if(g instanceof FollowOwnerGoal){kind=Goal.FOLLOW_OWNER;score=155;}
            else if(g instanceof BegGoal){kind=Goal.BEG;score=48;}
            else if(g instanceof AvoidEntityGoal<?>){kind=Goal.AVOID;score=158;}
            else if(g instanceof BreakDoorGoal){kind=Goal.BREAK_DOOR;score=116;}
            else if(g instanceof RemoveBlockGoal){kind=Goal.TRAMPLE_EGG;score=53;}
            else continue;
            if(w==current ? w.canContinueToUse() : w.canUse()){
                if(WolfChoice.ENABLED && species==Species.WOLF && kind==Goal.BREED){
                    if(legalBreed!=null)ambiguousBreed=true;
                    legalBreed=w;
                }
                goals.offer(kind,score);
                if(goals.best==kind)candidate=w;
            }
        }
    }
    void compete(Goals goals,ServerLevel level,Needs needs){
        candidate=null;
        legalBreed=null;
        ambiguousBreed=false;
        modelPickedMate=false;
        if(mob instanceof Villager v){
            if(v.isTrading())goals.offer(Goal.TRADE,180);
            else if(v.isSleeping())goals.offer(Goal.SLEEP,175);
            else if(Ecology.ENABLED && (v.getBrain().hasMemoryValue(MemoryModuleType.BREED_TARGET)
                || needs.hunger()>=5400 && VillageLife.food(v)>0))goals.offer(Goal.VILLAGE,145);
            else if(hasVillage(level,v) || Ecology.ENABLED && v.canBreed())goals.offer(Goal.VILLAGE,80);
        }else if(mob instanceof Bat bat){
            if(bat.tickCount>=nextRoost && (bat.isResting() || (goals.best==Goal.REST && needs.fatigue()>=7200))
                && ceiling(level)
                && level.getNearestPlayer(bat,4)==null)
                goals.offer(Goal.ROOST,148);
        }else{
            LivingEntity target=mob.getTarget();
            boolean enemy=target!=null && target.isAlive() && !Nano.test(mob) && mob.canAttack(target)
                && (mob instanceof Wolf || mob instanceof Zombie || mob instanceof Slime);
            // JEPA keeps managed prey on its own melee/cooldown path.
            if(enemy && (!Nano.managed(target) || !species.hunts(target.getType())
                || mob instanceof Wolf wolf && wolf.isTame())){
                if(mob instanceof Wolf wolf && wolf.isTame())goals.offer(Goal.DEFEND,170);
                else goals.offer(Goal.COMBAT,90+needs.hunger()/600);
            }
            if(mob instanceof Slime){
                if(mob.isInWater() || mob.isInLava())goals.offer(Goal.SWIM,220);
            }else if(mob instanceof Zombie){
                if(!Nano.test(mob) && !combat(goals.best))animalOrDoor(goals);
            }else if(!combat(goals.best) || mob instanceof Wolf wolf && wolf.isOrderedToSit()){
                animalOrDoor(goals);
            }
        }
    }
    void chooseWolf(Goals goals,Nano nano,Brain brain,float[] obs){
        if(goals.best!=Goal.FOLLOW_OWNER || goals.runner!=Goal.BREED
            || legalBreed==null || ambiguousBreed || candidate==null || !(mob instanceof Wolf wolf)
            || !(candidate.getGoal() instanceof FollowOwnerGoal))return;
        if(active()){
            // Continue only our own original choice while still legal.
            if(!choseMate || task!=Goal.BREED || current!=legalBreed)return;
        }else{
            if(wolfChoice==null)wolfChoice=new WolfChoice();
            if(!wolfChoice.preferMate(nano,brain,wolf,legalBreed,obs))return;
        }
        modelPickedMate=true;
        candidate=legalBreed;
        goals.runner=goals.best;
        goals.second=goals.score;
        goals.best=Goal.BREED;
        goals.score++;
    }
    void select(Goal chosen){
        Goal next=switch(chosen){
            case TEMPT,FOLLOW_PARENT,BREED,SIT,FOLLOW_OWNER,BEG,DEFEND,AVOID,COMBAT,
                SWIM,ROOST,TRADE,VILLAGE,SLEEP,BREAK_DOOR,TRAMPLE_EGG -> chosen;
            default -> Goal.IDLE;
        };
        if(Ecology.ENABLED && mob instanceof Villager v && next!=Goal.VILLAGE)
            v.getBrain().eraseMemory(MemoryModuleType.BREED_TARGET);
        if(next==task)return;
        stop();
        task=next;
        choseMate=task==Goal.BREED && candidate==legalBreed && wolfChoice!=null && modelPickedMate;
        if(!active())return;
        starts++;
        mob.getNavigation().stop();
        if(task==Goal.ROOST)((Bat)mob).setResting(true);
        if(candidate!=null && !combat(task)){
            current=candidate;
            current.start();
        }
    }
    void stop(){
        if(current!=null){current.stop();current=null;}
        if(combat(task))for(var w:nativeAI.jepaActions().getAvailableGoals())w.stop();
        if(task==Goal.ROOST){
            ((Bat)mob).setResting(false);
            nextRoost=mob.tickCount+40;
        }
        if(active()){
            mob.getNavigation().stop();
            mob.setZza(0);mob.setXxa(0);mob.setJumping(false);
        }
        task=Goal.IDLE;
        choseMate=false;
    }
    void tick(){
        nativeTicks++;
        var level=(ServerLevel)mob.level();
        if(task==Goal.ROOST){
            Bat bat=(Bat)mob;
            if(bat.isResting())nativeAI.jepaCustomStep(level);
            if(!bat.isResting())nextRoost=bat.tickCount+40;
            return;
        }
        if(Ecology.ENABLED && task==Goal.VILLAGE && mob instanceof Villager v && v.tickCount%20==0)
            VillageLife.eat(v);
        if(current!=null){
            if(fullTick() || current.requiresUpdateEveryTick()){
                // A partner may already have bred since the last auction.
                if(task!=Goal.BREED || mob instanceof Animal animal
                    && animal.isInLove() && current.canContinueToUse())current.tick();
            }
        }else if(combat(task)){
            var actions=nativeAI.jepaActions();
            if(fullTick())actions.tick();
            else actions.tickRunningGoals(false);
        }
        mob.getNavigation().tick();
        nativeAI.jepaCustomStep(level);
        mob.getMoveControl().tick();
        mob.getLookControl().tick();
        mob.getJumpControl().tick();
    }
    enum Driver {
        JEPA("jepa"), ECOLOGY("ecology"), NATIVE("native");
        final String id;
        Driver(String id){this.id=id;}
    }
    Driver driver(Fauna fauna){
        if(fauna!=null)return fauna.controlling()?Driver.ECOLOGY:Driver.NATIVE;
        return active()?Driver.NATIVE:Driver.JEPA;
    }
    String info(Fauna fauna,boolean caring){
        String detail=" driver="+(caring?Driver.ECOLOGY:driver(fauna)).id+" skill_ticks="+nativeTicks+" skill_starts="+starts;
        if(mob instanceof Villager v){
            var b=v.getBrain();
            detail+=" activity="+b.getActiveNonCoreActivity().map(a->a.getName()).orElse("none")
                +" job="+b.hasMemoryValue(MemoryModuleType.JOB_SITE)
                +" bed="+b.hasMemoryValue(MemoryModuleType.HOME)+" sleeping="+v.isSleeping();
            if(Ecology.ENABLED)detail+=" inventory_food="+VillageLife.food(v)+" trading="+v.isTrading()
                +" breed_target="+b.hasMemoryValue(MemoryModuleType.BREED_TARGET);
        }else if(mob instanceof Wolf w)detail+=" tamed="+w.isTame()+" sitting="+w.isInSittingPose();
        else if(mob instanceof Bat b)detail+=" hanging="+b.isResting();
        else if(mob instanceof Slime s)detail+=" size="+s.getSize();
        else if(mob instanceof Zombie z)detail+=" can_break="+z.canBreakDoors();
        else detail+=" baby="+mob.isBaby();
        if(wolfChoice!=null)detail+=wolfChoice.info();
        return detail+" target="+(mob.getTarget()==null?"none":mob.getTarget().getId());
    }
}
