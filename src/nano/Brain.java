package nano;

import java.util.Arrays;
import java.util.Locale;
import net.minecraft.core.BlockPos;
import nano.Goals.Goal;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.*;
import net.minecraft.world.entity.ambient.Bat;
import net.minecraft.world.entity.animal.wolf.Wolf;
import net.minecraft.world.entity.animal.Animal;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.phys.*;

// Species constraints, motivation and a small, shared-model receding-horizon planner.
final class Brain {
    final Mob bot;
    Mind mind;
    private final PathRetry paths=new PathRetry();
    private LocalSteer steer;
    private Destination route;
    private int retryRoute;
    boolean navigating(){return route!=null && route.active();}
    Destination assign(Vec3 point){
        if(!species.mayWalk() || !Double.isFinite(point.lengthSqr()))throw new IllegalArgumentException();
        cancelRoute();
        cancelPlan();
        return route=new Destination(Goal.TRAVEL,point,bot.tickCount);
    }
    void cancelRoute(){
        if(navigating())route.finish(bot,Destination.State.INTERRUPTED);
    }
    private boolean adaptiveApproach(){
        return history!=null && history.mode==Places.Mode.ADAPTIVE && !history.hasDanger() && !urgent();
    }
    private boolean inReach(){
        return food!=null && Vec3.atCenterOf(food).distanceToSqr(bot.position())<=2.25;
    }
    boolean checkRoute(){
        if(!navigating())return false;
        // Reaching the last visible food can end navigation before reaching
        // the walking node. The normal scheduled observation must confirm it.
        if(route.owner==Goal.FORAGE && adaptiveApproach() && bot.onGround() && !bot.isInWater() && inReach())
            route.finish(bot,Destination.State.ARRIVED);
        else if(!route.check(bot))return false;
        if(route.state==Destination.State.STALLED)retryRoute=bot.tickCount+80;
        speed=0;
        return true;
    }
    private boolean follow(Nano owner,ServerLevel level){
        if(!species.mayWalk() || skills.active())return false;
        Vec3 target;
        if(goal==Goal.TRAVEL)target=route.point;
        else if(goal==Goal.SEARCH && travel!=null)target=travel;
        else if(goal==Goal.RETURN && !(bot instanceof Wolf w && w.isTame()))target=home;
        else if(goal==Goal.FORAGE && (history==null || !history.hasDanger())){
            // Stand above solid food, or in the same cell as edible plants.
            target=Vec3.atBottomCenterOf(level.getBlockState(food).isSolidRender()?food.above():food);
        }else return false;
        if(!navigating() || !route.matches(goal,target)){
            if(bot.tickCount<retryRoute || bot.distanceToSqr(target)<=1)return false;
            cancelRoute();
            bot.getNavigation().stop();
            route=new Destination(goal,target,bot.tickCount);
        }
        stopSteering(owner.terrain);
        speed=species.speed;vertical=0;launch=false;bestRisk=0;
        motion="navigate";
        return true;
    }
    final Species species;
    final Skills skills;
    final Memory memory;
    final Herd social;
    final Company company;
    private int groupId=-1,directSightings;
    final Vision.Sight sight=new Vision.Sight();
    private final Vec3 home;
    private int cooldown, nextTurn;
    private float health, wander, speed, vertical;
    final Goals goals=new Goals();
    final Fauna fauna;
    Goal goal=Goal.IDLE;
    Needs needs;
    Nutrition nutrition;
    Ecology.Pair pair;
    FamilyCare care;
    Migration migration;
    Vec3 travel;
    void exploreHabitat(Nano owner,ServerLevel level,boolean eligible){
        boolean hungry=eligible && goal==Goal.SEARCH && goals.wantsFood(needs);
        if(migration==null && hungry && Migration.eligible(species) && (fauna!=null || species==Species.COW))
            migration=new Migration();
        travel=migration==null?null:migration.seek(owner,level,this,hungry);
    }
    boolean caring(){return goal==Goal.REJOIN || goal==Goal.TEND;}
    int nextMateCheck;
    private long consumed;
    void cancelCourt(){if(pair!=null)pair.cancel();}
    boolean canCourt(long now){
        return species.pairs() && nutrition.ready(now)
            && bot instanceof Animal animal && animal.getAge()==0 && !animal.isInLove()
            && !(animal instanceof Wolf w && w.isTame())
            && needs.hunger()<5400 && needs.fatigue()<7200
            && !urgent() && memory.recent(Memory.DANGER,bot.tickCount)<0
            && !skills.active() && !navigating() && goal!=Goal.EAT && goal!=Goal.REST
            && bot.isAlive() && bot.getHealth()>=bot.getMaxHealth()*.75f
            && species.feedingHabitat(bot) && (fauna==null || fauna.eligible())
            && !bot.isVehicle() && !bot.isPassenger() && !bot.isSleeping() && !bot.isNoAi();
    }
    void spend(long now){
        nutrition=nutrition.spent(now);
        Lineages.saveNutrition(bot,nutrition);
        ((Animal)bot).setAge(Nutrition.COOLDOWN);
    }
    void nourish(Nano owner,int actual){
        if(!Ecology.ENABLED || actual<=0)return;
        if(migration!=null)migration.ate(bot);
        Meal.paid(this);
        consumed+=actual;
        owner.ecology.foodUsed+=actual;
        var next=nutrition.gain(actual);
        if(next!=nutrition){
            nutrition=next;
            Lineages.saveNutrition(bot,next);
        }
    }
    long digestAt;
    long digestionLeft(){
        return digestAt==0?0:Math.max(0,digestAt-bot.level().getGameTime());
    }
    int chewAt,chews,digested;
    private static String grandparents(Mind.Parents p){
        return " grand_a1="+(p==null || p.aa()==null?"none":p.aa())
            +" grand_a2="+(p==null || p.ab()==null?"none":p.ab())
            +" grand_b1="+(p==null || p.ba()==null?"none":p.ba())
            +" grand_b2="+(p==null || p.bb()==null?"none":p.bb());
    }
    String ecologyInfo(){
        if(!Ecology.ENABLED)return "";
        return " nutrition="+nutrition.reserve()+" ready_at="+nutrition.readyAt()
            +" parent_a="+(mind.parents()==null?"none":mind.parents().a())
            +" parent_b="+(mind.parents()==null || mind.parents().b()==null?"none":mind.parents().b())
            +grandparents(mind.parents())
            +" family_id="+(caring() && care!=null?care.id():-1)
            +" consumed="+consumed+" courting="+(pair==null?0:pair.contact)
            +" digest_at="+digestAt+" digest_ticks="+digestionLeft()+" chews="+chews+" digested="+digested
            +(migration==null?" migration_starts=0 migration_success=0 migration_steps=0 migration_probes=0":migration.info())
            +(combat==null?"":combat.info())
            +(fauna==null?"":fauna.info())
            +" age_ticks="+(bot instanceof AgeableMob animal?animal.getAge():0);
    }
    void overrideNeeds(Needs value){
        if(Ecology.ENABLED){cancelCourt();activeTicks=0;}
        setNeeds(value);
    }
    int activeTicks,panicUntil,foodUntil,restTicks,eatTicks,bites;
    private BlockPos food;
    private boolean foodSeen,focused;
    private int focusRays,pruned;
    PlaceMemory history;
    private final FoodSearch foodSearch;
    private final HuntSearch huntSearch;
    void memoryMode(Places.Mode mode){
        history=mode!=Places.Mode.OFF && species.remembers()?new PlaceMemory(bot,mode):null;
        if(fauna!=null)fauna.forgetRoute();
    }
    String motion="idle", seen="none";
    double bestRisk;
    int decisions,changed,hits,doors,jumps,damage;
    private boolean launch;
    boolean interruptAlarm(ServerLevel level){
        return social!=null && social.interrupt(bot.tickCount<panicUntil,Herd.clock(level));
    }
    boolean urgent(){
        return bot.tickCount<panicUntil || !bot.fireImmune() && (bot.isOnFire() || bot.isInLava()) || bot.getAirSupply()<0
            || bot.getTarget()!=null || goal==Goal.FLEE || goal==Goal.PURSUE || goal==Goal.COMBAT
            || goal==Goal.DEFEND;
    }
    boolean responsive(){
        return pair!=null || caring() || skills.active() || goal==Goal.EAT || goal==Goal.FORAGE || goal==Goal.REST
            || bot.isInWater() || bot.isSleeping() || bot.isBaby()
            || bot instanceof Wolf wolf && wolf.isTame()
            || bot instanceof net.minecraft.world.entity.animal.Animal animal && animal.isInLove()
            || bot instanceof net.minecraft.world.entity.npc.villager.Villager v && v.isTrading();
    }

    Brain(Mob bot,Mind mind) {
        this.mind=mind;
        this.bot=bot;species=Species.of(bot);
        fauna=species.extended()?new Fauna(this):null;
        foodSearch=FoodSearch.ENABLED && (species==Species.COW || species==Species.SLIME)?new FoodSearch():null;
        huntSearch=HuntSearch.ENABLED && (species==Species.ZOMBIE || species==Species.WOLF)?new HuntSearch():null;
        social=species==Species.COW && Herd.MODE!=Herd.Mode.OFF?new Herd(bot):null;
        company=Company.supported(species)?new Company(bot):null;
        if(social!=null)sight.contacts=new Herd.Contacts();
        skills=new Skills(bot,species);
        memory=new Memory(species.memory);
        needs=Lineages.body(bot);
        if(Ecology.ENABLED)digestAt=Lineages.digestAt(bot);
        nutrition=Ecology.ENABLED?Lineages.nutrition(bot):Nutrition.EMPTY;
        home=bot.position();health=bot.getHealth();
    }
    void reset(){
        cancelRoute();route=null;retryRoute=0;
        skills.stop();
        paths.reset();
        groupId=-1;care=null;travel=null;
        if(migration!=null)migration.cancel();
        if(social!=null)social.reset();
        if(company!=null)company.reset();
        if(history!=null)history.reset();
        if(foodSearch!=null)foodSearch.reset();
        if(huntSearch!=null)huntSearch.reset();
        memory.clear();sight.clear();health=bot.getHealth();speed=0;vertical=0;
        launch=false;nextTurn=0;panicUntil=0;food=null;
        activeTicks=0;goal=goals.best=Goal.IDLE;
    }
    void injury(String cause) {
        var level=(ServerLevel)bot.level();
        mind=mind.hurt(cause,level.dimension().identifier().toString(),bot.getX(),bot.getZ(),
            level.getServer().overworld().getGameTime());
        Lineages.save(bot,mind);
        if(history!=null)history.hurt(mind.dimension(),mind.when());
    }
    void sensePain(){sensePain(null);}
    void sensePain(String cause){
        if(bot.getHealth()<health){
            memory.put(Memory.PAIN,bot.getX(),bot.getZ(),bot.tickCount);
            var source=bot.getLastDamageSource();
            injury(cause!=null?cause:source==null?"unknown":source.getMsgId());
            cancelCourt();
            damage++;
            panicUntil=bot.tickCount+40;
        }
        health=bot.getHealth();
    }
    String info(){
        return String.format(Locale.ROOT,
            "species=%s rays=%d memory=%d depth=%d interval=%d goal=%s seen=%s motion=%s decisions=%d model_changed=%d risk=%.5f hits=%d doors=%d jumps=%d damage=%d hp=%.1f hunger=%.1f fatigue=%.1f score=%d runner=%s runner_score=%d eat_ticks=%d rest_ticks=%d bites=%d",
            species.id(),species.rays,species.memory,species.depth,species.interval,goal.name().toLowerCase(Locale.ROOT),seen,motion,
            decisions,changed,bestRisk,hits,doors,jumps,damage,bot.getHealth(),
            needs.hunger()/120f,needs.fatigue()/120f,goals.score,goals.runner.name().toLowerCase(Locale.ROOT),
            goals.second,eatTicks,restTicks,bites)+skills.info(fauna,caring())+" thinking="+planning()+" async_applied="+accepted
            +" focused="+focused+" focus_rays="+focusRays+" pruned="+pruned+" food_seen="+foodSeen+" memory_mode="+(history==null?"off":history.mode.name().toLowerCase(Locale.ROOT))
            +" route="+(route==null?"none":route.state.name().toLowerCase(Locale.ROOT))
            +" steering="+(steer!=null && steer.active())
            +(history==null?" places=0 recall=none misses=0 rescan_rays=0 rescan_hits=0 safe_visits=0 learned_meals=0 learned_hurts=0":history.info())
            +(company==null?"":company.info(Herd.clock((ServerLevel)bot.level())))
            +(species==Species.COW?Herd.info(social,Herd.clock((ServerLevel)bot.level()))+" group_id="+groupId+" direct="+directSightings:"");
    }
    void setNeeds(Needs value){
        if(value.equals(needs))return;
        needs=value;
        Lineages.saveBody(bot,needs);
    }
    void prepareSight(boolean deciding){
        sight.seekFood=deciding && seekingFood();
        boolean search=sight.seekFood && history!=null && !urgent();
        sight.checkSite=search?history.checkSite():null;
        sight.sweepPitch=search?history.sweepPitch():0;
        sight.preferNearFood=search && adaptiveApproach();
        sight.followFood=search && history.mode==Places.Mode.ADAPTIVE
            && (goal==Goal.FORAGE || sight.preferNearFood && goal==Goal.EAT)?food:null;
    }
    boolean seekingFood(){return species.grazes() && goals.wantsFood(needs);}

    // Check the ground at the animal and already-seen food only. A downward
    // ray can lose a nearby block as the animal walks over it.
    private BlockPos findFood(ServerLevel level,int now){
        if(!seekingFood())return null;
        var here=bot.blockPosition();
        if(Pasture.available(level,here,species,level.getBlockState(here)))return here;
        if(bot.onGround() && Pasture.available(level,here.below(),species,level.getBlockState(here.below())))return here.below();
        if(sight.food!=null){
            foodUntil=now+40;
            return sight.food;
        }
        // Adaptive cows already re-checked the visible surface and occluders.
        if(sight.followFood!=null)return null;
        if(food!=null && now<=foodUntil && food.distSqr(here)<144 && Pasture.available(level,food,species,level.getBlockState(food))){
            var hit=level.clip(new ClipContext(bot.getEyePosition(),Vec3.atCenterOf(food),
                ClipContext.Block.OUTLINE,ClipContext.Fluid.ANY,bot));
            if(hit.getType()==HitResult.Type.BLOCK && hit.getBlockPos().equals(food))return food;
        }
        return null;
    }
    private float goalYaw(ServerLevel level,Nano nano,float[] observation){
        int now=bot.tickCount;
        LivingEntity target=sight.target;
        seen=target==null?"none":net.minecraft.core.registries.BuiltInRegistries.ENTITY_TYPE.getKey(target.getType()).getPath();
        boolean tame=bot instanceof Wolf wolf && wolf.isTame();
        if(sight.priority==4 || (sight.priority==3 && !tame && Nano.managed(target)))
            memory.put(sight.priority==4?Memory.DANGER:Memory.FOOD,target.getX(),target.getZ(),now);
        int danger=memory.recent(Memory.DANGER,now),prey=memory.recent(Memory.FOOD,now);
        boolean emergency=danger>=0 || now<panicUntil || bot.isOnFire() || bot.isInLava()
            || bot.getAirSupply()<0;
        boolean safe=!emergency && !bot.isInWater() && (species.flies() || bot.onGround());
        BlockPos previousFood=food;
        focused=sight.focused;
        focusRays=sight.focusRays;
        pruned=sight.pruned;
        foodSeen=sight.food!=null;
        food=findFood(level,now);
        sight.followPlant=sight.preferNearFood && food!=null && !level.getBlockState(food).isSolidRender();
        boolean near=inReach();
        boolean eating=safe && goal==Goal.EAT && near && food.equals(previousFood);
        boolean resting=safe && (goal==Goal.REST || skills.resting());
        if(resting)restTicks+=activeTicks;
        int hungerBefore=needs.hunger();
        Needs next=needs.advance(activeTicks,species.metabolism,speed>0 || skills.active()?species.effort:1,
            goal==Goal.FLEE,resting,eating);
        if(eating && Ecology.ENABLED){
            int taken=Pasture.consume(level,food,species,hungerBefore-next.hunger());
            next=new Needs(hungerBefore-taken,next.fatigue());
            nourish(nano,taken);
            boolean available=Pasture.available(level,food,species,level.getBlockState(food));
            if(taken>0 && species==Species.SLIME && (!available || !goals.wantsFood(next))
                && Pasture.stripMoss(level,food)){
                available=false;
                Meal.begin(this);
            }
            if(!available){
                food=null;near=false;sight.followPlant=false;
            }
        }
        if(eating && next.hunger()<hungerBefore)eatTicks+=activeTicks;
        setNeeds(next);
        activeTicks=0;
        LivingEntity owner=tame?((Wolf)bot).getOwner():null;
        Vec3 back=(owner!=null?owner.position():tame?bot.position():home).subtract(bot.position());
        double spacing=16-7.5*mind.social();
        if(species==Species.COW && sight.priority==4)directSightings++;
        if(social!=null){
            boolean blocked=emergency || bot.isInWater() || nano.collecting() || skills.active();
            social.observe(nano,bot,sight,Herd.clock(level),spacing,Social.access(blocked,safe));
            target=sight.target;
        }
        boolean group=sight.priority==2 && sight.distance>spacing;
        Goal previous=goal;
        goals.choose(needs,emergency,safe,!tame && prey>=0,group,back.horizontalDistanceSqr(),
            food!=null,near,mind.social(),mind.curiosity(),navigating()?route.owner:Goal.IDLE);
        skills.compete(goals,level,needs);
        if(WolfChoice.ENABLED && species==Species.WOLF && !emergency)
            skills.chooseWolf(goals,nano,this,observation);
        if(social!=null && social.react(nano,goals.best))goals.offer(Goal.FLEE,100);
        if(Ecology.ENABLED && safe){
            FamilyCare.compete(nano,level,this,goals);
            nano.ecology.compete(nano,level,this,goals);
        }
        if(company!=null && safe)company.decide(nano,level,this,null);
        goal=goals.best;
        if(goal!=Goal.COURT)cancelCourt();
        groupId=goal==Goal.GROUP?(company!=null && company.guiding()?company.peer():target.getId()):-1;
        if(navigating() && goal!=route.owner)cancelRoute();
        if(goal!=previous && !skills.active())bot.getNavigation().stop();
        skills.select(goal);
        if(history!=null && species==Species.WOLF){
            history.decided(level,goal==Goal.FLEE,goal==Goal.PURSUE || goal==Goal.COMBAT,false);
            if(goal==Goal.SEARCH && !emergency && !skills.active()){
                var site=history.recall(level,null);
                if(site!=null)return (float)Math.toDegrees(Math.atan2(bot.getX()-site.x()-.5,site.z()+.5-bot.getZ()));
            }else history.interrupt();
        }
        if(history!=null && species==Species.COW){
            history.scanned(sight);
            if(goal!=Goal.SEARCH)history.interrupt();
            history.observe(level,eating?previousFood:food,eating && needs.hunger()<hungerBefore,safe && !urgent());
            // Hunger may have crossed the search threshold during advance().
            // A skipped food scan is never evidence that a remembered patch is empty.
            if(goal==Goal.SEARCH && sight.seekFood && !emergency && !skills.active()){
                var site=history.recall(level,sight.emptySite);
                if(history.sweepPitch()>0)return bot.getYRot();
                if(site!=null)return (float)Math.toDegrees(Math.atan2(bot.getX()-site.x()-.5,site.z()+.5-bot.getZ()));
            }
        }
        if(skills.active())return bot.getYRot();
        if(goal==Goal.FLEE && bot.isSleeping())bot.stopSleeping();
        switch(goal){
            case FLEE -> {
                if(danger>=0)return (float)memory.bearing(danger,bot.getX(),bot.getZ())+180;
                if(social!=null && social.received())return social.escape();
                int pain=memory.recent(Memory.PAIN,now);
                if(pain>=0)return (float)memory.bearing(pain,bot.getX(),bot.getZ())+180;
                return bot.getYRot();
            }
            case PURSUE -> {return (float)memory.bearing(prey,bot.getX(),bot.getZ());}
            case GROUP -> {
                Vec3 point=company!=null && company.guiding()?company.point():target.position();
                return (float)Math.toDegrees(Math.atan2(bot.getX()-point.x,point.z-bot.getZ()));
            }
            case RETURN -> {return (float)Math.toDegrees(Math.atan2(-back.x,back.z));}
            case FORAGE -> {return (float)Math.toDegrees(Math.atan2(bot.getX()-food.getX()-.5,food.getZ()+.5-bot.getZ()));}
            case EAT, REST, TRAVEL, COURT, REJOIN, TEND -> {return bot.getYRot();}
            default -> {}
        }
        if(now>=nextTurn || bot.horizontalCollision){
            wander=bot.getYRot()+(bot.getRandom().nextFloat()-.5f)*(bot.horizontalCollision?240:52);
            nextTurn=now+10+(int)(20*(1-mind.curiosity()))+bot.getRandom().nextInt(40);
        }
        return wander;
    }

    void release(){
        cancelRoute();
        if(fauna!=null)fauna.release();
        skills.stop();
        bot.getNavigation().stop();bot.setZza(0);bot.setXxa(0);bot.setJumping(false);
    }
    void restoreHeading(){
        if(steer!=null)steer.restore(bot);
    }
    void stopSteering(Terrain terrain){
        if(steer!=null){
            steer.restore(bot);
            steer.stop(terrain);
            steer=null;
        }
    }
    private boolean steer(Nano owner,double dx,double dz){
        Terrain terrain=owner.terrain;
        if(steer==null || !steer.active()){
            if(!bot.horizontalCollision && !launch)return false;
            if(steer!=null && steer.needsPath(bot.tickCount))return false;
            if(!paths.ready(bot.tickCount,bot.blockPosition().asLong(),goal))return false;
        }
        if(speed==0 || !bot.getNavigation().isDone() || !PathRetry.routine(goal)
            || urgent() || responsive() || owner.collecting()){
            stopSteering(terrain);return false;
        }
        if(steer==null)steer=new LocalSteer();
        return steer.tick(bot,terrain,goal,dx,dz,speed/.16);
    }
    // Runs during serverAiStep. Vanilla LivingEntity.aiStep performs travel exactly once.
    void move(Nano owner,boolean hold) {
        activeTicks++;
        if(caring()){
            if(care!=null && !hold && !owner.collecting())care.drive(this);
            else {bot.getNavigation().stop();bot.setZza(0);bot.setXxa(0);}
            return;
        }
        if(goal==Goal.COURT){
            if(pair!=null && !hold && !urgent() && !owner.collecting())pair.drive(this);
            else {bot.setZza(0);bot.setXxa(0);}
            return;
        }
        if(skills.active()){stopSteering(owner.terrain);skills.tick();return;}
        if(navigating()){
            if(goal==route.owner)route.tick(bot,owner.terrain,species.speed/.16);
            return;
        }
        // Avoid following a stale heading indefinitely under a very low budget.
        if(hold){speed=vertical=0;launch=false;}
        double rad=Math.toRadians(bot.getYRot());
        double dx=-Math.sin(rad),dz=Math.cos(rad);
        if(species.mayWalk()){
            var path=bot.getNavigation();
            if(speed==0)path.stop();
            boolean local=owner.terrain.enabled && steer(owner,dx,dz);
            if(!local && speed>0 && bot.horizontalCollision && path.isDone() && (bot.onGround() || bot.isInWater())
                && paths.allow(bot.tickCount,bot.blockPosition().asLong(),goal,urgent())){
                if(steer!=null)steer.attemptedPath();
                owner.terrain.moveTo(bot,bot.getX()+dx*3,bot.getY(),bot.getZ()+dz*3,speed/.16,false);
            }
            if(!path.isDone())path.tick();
            else if(!local && speed>0)bot.getMoveControl().setWantedPosition(bot.getX()+dx,bot.getY(),bot.getZ()+dz,speed/.16);
            if(!local && launch && bot.onGround()){bot.getJumpControl().jump();jumps++;}
            if(bot.isInWater())bot.getJumpControl().jump();
            bot.getMoveControl().tick();
            bot.getJumpControl().tick();
            if(Ecology.ENABLED && goal==Goal.EAT && food!=null)
                bot.getLookControl().setLookAt(bot.getX()+dx,food.getY()+.5,bot.getZ()+dz);
            else bot.getLookControl().setLookAt(bot.getX()+dx*2,bot.getEyeY(),bot.getZ()+dz*2);
            bot.getLookControl().tick();
        } else {
            if(species.flies())((Bat)bot).setResting(false);
            else if(launch && bot.onGround()){bot.jumpFromGround();jumps++;}
            double up=species.flies()?vertical:bot.isInWater()?.1:bot.getDeltaMovement().y;
            float pace=species.flies() || !bot.onGround()?speed:0;
            if(bot.hurtTime<8)bot.setDeltaMovement(dx*pace,up,dz*pace);
        }
        launch=false;
    }

    private Combat combat;
    Combat combat(){
        if(combat==null)combat=new Combat();
        return combat;
    }
    boolean strike(ServerLevel level,LivingEntity victim){
        return Ecology.ENABLED?combat().strike(level,bot,victim):bot.doHurtTarget(level,victim);
    }
    private void bite(Nano owner,LivingEntity victim){
        int taken=Prey.take(victim,Math.min(needs.hunger(),Needs.MAX/4));
        if(taken<=0)return;
        var next=new Needs(needs.hunger()-taken,needs.fatigue());
        nourish(owner,needs.hunger()-next.hunger());
        setNeeds(next);
        bites++;
        if(fauna!=null)fauna.atePrey();
        if(history!=null)history.hunted((ServerLevel)bot.level());
    }
    void nativeHit(Nano owner,LivingEntity victim){
        if(Ecology.ENABLED){
            hits++;
            if(combat().impact(this,victim) && needs.hunger()>0)bite(owner,victim);
            return;
        }
        if(!skills.active())return;
        hits++;
        if(goal==Goal.COMBAT && species.hunts(victim.getType()) && needs.hunger()>0){
            bite(owner,victim);
        }
    }
    private boolean attack(Nano owner,ServerLevel level,float[] a) {
        LivingEntity target=sight.target;
        if(target==null || !species.hunts(target.getType()) || !Nano.managed(target)
            || bot.tickCount<cooldown || !bot.isWithinMeleeAttackRange(target)
            || !bot.hasLineOfSight(target) || !bot.canAttack(target))return false;
        cooldown=bot.tickCount+20;
        bot.swingForAttack(net.minecraft.world.InteractionHand.MAIN_HAND);
        // Ecology credits actual hits inside the damage/death callback,
        // before the loot observer decides whether this kill was paid.
        if(strike(level,target) && !Ecology.ENABLED){
            hits++;
            if(needs.hunger()>0){bite(owner,target);}
        }
        a[10]=1;
        return true;
    }
    private boolean open(ServerLevel level,float[] obs,float[] a) {
        if(!species.opens() || obs[59]!=1 || obs[56]>.2f)return false;
        Vec3 eye=bot.getEyePosition();
        var hit=level.clip(new ClipContext(eye,eye.add(Vec3.directionFromRotation(bot.getXRot(),bot.getYRot()).scale(2.4)),
                ClipContext.Block.OUTLINE,ClipContext.Fluid.NONE,bot));
        if(hit.getType()!=HitResult.Type.BLOCK)return false;
        var block=level.getBlockState(hit.getBlockPos());
        if(!(block.getBlock() instanceof DoorBlock door) || !DoorBlock.isWoodenDoor(block) || door.isOpen(block))return false;
        door.setOpen(bot,level,block,hit.getBlockPos(),true);
        a[12]=1;doors++;
        return true;
    }
    private static float wrap(float degrees){return (float)Math.IEEEremainder(degrees,360);}
    static void facing(float[] action,float yaw){
        action[14]=(float)Math.sin(Math.toRadians(yaw));
        action[15]=(float)Math.cos(Math.toRadians(yaw));
    }
    // The ticket is held only by the server. Workers cannot navigate to a Mob,
    // level, goal, memory or recorder from their detached numeric snapshot.
    private final Inference.Ticket pending=new Inference.Ticket();
    private double requestX,requestY,requestZ;
    private float expectedYaw;
    private boolean grounded;
    private long accepted;
    void cancelPlan(){pending.cancel();}
    boolean planning(){return pending.pending();}
    void receive(Nano owner,float[] action){
        if(!pending.pending())return;
        if(navigating() || urgent() || responsive() || owner.collecting() || bot.horizontalCollision
            || bot.onGround()!=grounded || bot.distanceToSqr(requestX,requestY,requestZ)>1
            || Math.abs(wrap(bot.getYRot()-expectedYaw))>5){
            cancelPlan();return;
        }
        Inference.Job job=owner.inference.take(pending);
        if(job==null)return;
        accepted++;
        bestRisk=job.risk;
        if(job.index!=job.in.reflex)changed++;
        System.arraycopy(job.in.actions[job.index],0,action,0,16);
        act(action,job.in.yaw,true);
    }
    private void act(float[] action,float yaw,boolean mayLaunch){
        float angle=yaw+action[7]*180;
        bot.setYRot(angle);bot.setYHeadRot(angle);bot.setYBodyRot(angle);bot.setXRot(0);
        speed=action[0]==0?0:species.speed*(action[6]==1?1.3f:1);
        launch=mayLaunch && action[4]>0 && !species.flies();
        motion=goal==Goal.REST?"rest":goal==Goal.EAT?"eat":action[10]>0?"attack":action[12]>0?"open":speed==0?"wait":species.flies()?"fly":launch?"jump":species.mayWalk()?"walk":"hop";
    }
    void decide(Nano owner,ServerLevel level,float[] obs,float[] action,int rays,int depth) {
        decisions++;
        float yaw=bot.getYRot(),desired=goalYaw(level,owner,obs);
        if(species==Species.COW && Migration.ENABLED){
            exploreHabitat(owner,level,history==null || !history.recalling());
            if(travel==null && navigating() && route.owner==Goal.SEARCH)cancelRoute();
        }
        // Do not compete with place recall, danger responses or native skills.
        if(foodSearch!=null)foodSearch.observe(goal==Goal.SEARCH && sight.seekFood && history==null
            && !urgent() && !skills.active() && bot.onGround() && !bot.isInWater(),yaw);
        float inspect=0;
        if(huntSearch!=null){
            boolean searching=goal==Goal.SEARCH && goals.wantsFood(needs) && sight.priority<3
                && !urgent() && !responsive() && bot.onGround();
            if(huntSearch.move(searching,obs,yaw,bot.getX(),bot.getZ()))desired=huntSearch.heading();
            inspect=huntSearch.glance();
        }
        if(goal==Goal.COURT || caring()){
            stopSteering(owner.terrain);
            speed=vertical=0;launch=false;bestRisk=0;motion=goal.name().toLowerCase(Locale.ROOT);
            return;
        }
        if(follow(owner,level))return;
        cancelRoute();
        if(skills.active()){
            speed=vertical=0;launch=false;bestRisk=0;
            motion=goal.name().toLowerCase(Locale.ROOT);
            return;
        }
        float pitch=bot.getXRot();
        boolean stationary=goal==Goal.REST || goal==Goal.EAT;
        boolean contact=stationary || (goal==Goal.PURSUE && attack(owner,level,action)) || open(level,obs,action);
        boolean blocked=bot.horizontalCollision || ((obs[58]==1 || obs[59]==1) && obs[56]<.09);
        boolean fly=species.flies();
        if(fly){
            if(stationary)vertical=0;
            else if(goal==Goal.FORAGE)vertical=(float)Math.clamp(food.getY()+.5-bot.getY(),-.10,.10);
            else if(bot.verticalCollision || bot.onGround())vertical=bot.verticalCollisionBelow?.10f:-.10f;
            else if(Math.abs(home.y-bot.getY())>2)vertical=bot.getY()<home.y?.08f:-.08f;
            else if(decisions%4==1)vertical=bot.getRandom().nextBoolean()?.07f:-.07f;
        }
        Planner.Input input=owner.input;
        Model model=contact?null:owner.model();
        input.count=contact?1:species.mayWalk() && bot.onGround()?5:4;
        input.depth=depth;input.yaw=yaw;input.curiosity=mind.curiosity();input.aversion=mind.aversion();
        input.reflex=0;
        bestRisk=0;
        double baseline=Double.NEGATIVE_INFINITY;
        String dimension=level.dimension().identifier().toString();
        long clock=level.getServer().overworld().getGameTime();
        boolean avoid=history!=null && history.hasDanger() && !urgent() && !contact;
        boolean detouring=false;
        if(avoid && (goal==Goal.FORAGE || goal==Goal.SEARCH)){
            float direct=desired;
            desired=history.detour(dimension,clock,direct,food);
            detouring=desired!=direct || history.followingDetour();
        }
        // An unrelated or expired injury must not change SEARCH turn preferences.
        boolean exploring=goal==Goal.EXPLORE || (goal==Goal.SEARCH && !detouring);
        float offset=wrap(desired-yaw);
        for(int i=0;i<input.count;i++){
            float[] candidate=input.actions[i];
            float glance=foodSearch!=null?foodSearch.glance(i):i==3?inspect:0;
            boolean wait=i==3 || contact || glance!=0;
            float turn=contact?0:glance!=0?glance:wrap(offset+(i==1?-60:i==2?60:0));
            float heading=yaw+turn;
            boolean jump=!wait && (i==4 || (species==Species.SLIME && bot.onGround()));
            Arrays.fill(candidate,0);
            if(contact)System.arraycopy(action,0,candidate,0,16);
            candidate[0]=wait?0:1;
            candidate[4]=jump || (!fly && bot.isInWater())?1:0;
            candidate[6]=!wait && goal==Goal.FLEE?1:0;
            candidate[7]=turn/180;
            candidate[8]=-pitch/180;
            facing(candidate,yaw);
            double rad=Math.toRadians(heading);
            double stride=wait?0:species.speed*species.interval;
            double px=bot.getX()-Math.sin(rad)*stride,pz=bot.getZ()+Math.cos(rad)*stride;
            double cost=Math.max(memory.cost(px,pz,bot.tickCount),mind.echo(dimension,px,pz,clock));
            // A small exploration bonus for looking, still subject to JEPA and pain.
            double base=(glance!=0?.08:-(i==1 || i==2?(exploring?.025:.5):wait?.4:i==4?.08:0))-cost*1.5;
            // Learned species-independent aversions only use currently sampled rays.
            if(!wait && Math.abs(turn)<=75){
                int ray=8*(12+Math.clamp(Math.round(turn/30),-2,2));
                if(obs[ray+5]>0)base-=.2*mind.heat();
                if(obs[ray+1]>0 && !fly && rays>5)base-=.08*mind.falls();
                if(sight.priority==4 && Math.abs(turn)<40)base-=.1*mind.attacks();
            }
            if(blocked && Math.abs(turn)<30 && !jump && !wait)base-=1;
            if(avoid)base-=3*history.cost(dimension,px,pz,clock,detouring || goal==Goal.FORAGE);
            input.bases[i]=base;
            if(base>baseline){baseline=base;input.reflex=i;}
        }
        if(model!=null)System.arraycopy(obs,0,input.obs,0,input.obs.length);
        int chosen=input.reflex;
        boolean queued=false;
        if(model!=null){
            if(owner.inference.workers>0 && model.scored && !owner.collecting()
                && owner.profile()!=Scheduler.Profile.FULL && !urgent() && !responsive()
                // A grounded slime's only way to move is a committed jump.
                && !(species==Species.SLIME && bot.onGround())
                && !bot.horizontalCollision){
                // Bounded overload policy: continue with the best legal rule
                // command. Never run queued work on the server as backpressure.
                queued=owner.inference.submit(pending,model,input);
            }else{
                long begin=System.nanoTime();
                chosen=owner.planner.choose(model,input);
                bestRisk=owner.planner.risk;
                owner.infer.add(System.nanoTime()-begin);
                if(chosen!=input.reflex)changed++;
            }
        }
        System.arraycopy(input.actions[chosen],0,action,0,16);
        // While waiting, follow the legal reflex direction without committing
        // to a jump. Attacks/door use and other one-shot effects never queue.
        act(action,yaw,!queued);
        if(queued){
            requestX=bot.getX();requestY=bot.getY();requestZ=bot.getZ();
            expectedYaw=bot.getYRot();grounded=bot.onGround();
        }
    }
}
