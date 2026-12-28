package nano;

import java.util.Arrays;
import java.util.Locale;
import nano.Scheduler.Tier;
import net.minecraft.server.level.*;
import net.minecraft.world.entity.*;
import net.minecraft.world.phys.Vec3;

final class Actor {
    final LivingEntity entity;
    final boolean player;
    final Brain brain;
    final float[] action=new float[16];
    float[] obs=new float[128],next=new float[128];
    private ServerLevel last;
    private int phase,untilDecision;
    private long lastFaunaTick;
    private float yaw,pitch;
    private Vec3 start;
    final Scheduler.Ticket ticket=new Scheduler.Ticket();
    Tier tier=Tier.NEAR;
    private int rays,depth,interval,scans;
    private boolean priority,collided;
    String info(){
        return "tier="+tier.name().toLowerCase(Locale.ROOT)+" rays_now="+rays
            +" depth_now="+depth+" interval_now="+interval+" deferrals="+ticket.deferrals
            +" wait_now="+ticket.waits;
    }
    private Tier costTier(Nano owner,ServerLevel level,boolean pin){
        if(pin || owner.profile()==Scheduler.Profile.FULL)return Tier.NEAR;
        double nearest=Double.POSITIVE_INFINITY;
        if(!level.players().isEmpty()){
            var viewer=level.getNearestPlayer(entity,57);
            nearest=viewer==null?Double.MAX_VALUE:entity.distanceToSqr(viewer);
        }
        return Scheduler.tier(owner.profile(),owner.population(),nearest,false);
    }
    private boolean schedule(Nano owner,ServerLevel level,boolean recording){
        // Both participants must reobserve and settle needs on the birth tick.
        boolean finalCheck=brain.pair!=null && brain.pair.finalCheck();
        if(finalCheck)untilDecision=0;
        boolean danger=brain.urgent();
        boolean pin=danger || recording || brain.responsive();
        // Changes of threat and nearby players may shorten a remote interval.
        // Never cut a five-tick training pair short.
        if(!recording && untilDecision>0){
            if(danger && !priority || pin && tier!=Tier.NEAR)untilDecision=0;
            else if(entity.horizontalCollision && !collided && tier!=Tier.NEAR)
                untilDecision=Math.min(untilDecision,2);
            else if(tier!=Tier.NEAR && (entity.tickCount+entity.getId())%5==0
                && costTier(owner,level,pin).ordinal()<tier.ordinal())untilDecision=0;
        }
        collided=entity.horizontalCollision;
        priority=danger;
        if(untilDecision!=0){
            brain.receive(owner,action);
            return true;
        }
        brain.cancelPlan();
        boolean bypass=recording || danger || owner.profile()==Scheduler.Profile.FULL;
        if(!owner.scheduler.admit(ticket,bypass)){
            brain.move(owner,finalCheck || ticket.waits>5);
            return false;
        }
        tier=costTier(owner,level,pin);
        var species=brain.species;
        // Periodically restore vertical coverage, and keep it while foraging.
        rays=tier.rays(species.rays,brain.seekingFood() || (++scans&3)==0);
        depth=Math.min(species.depth,tier.depth);
        interval=tier.interval(species.interval);
        return true;
    }
    Actor(LivingEntity e,Mind mind){
        entity=e;player=e instanceof ServerPlayer;
        brain=player?null:new Brain((Mob)e,mind);
    }
    Destination assign(Vec3 point){
        if(last==null)last=(ServerLevel)entity.level();
        phase=untilDecision=0;
        return brain.assign(point);
    }
    void reset(Nano owner){
        phase=untilDecision=0;
        if(!player){brain.cancelCourt();brain.cancelRoute();brain.cancelPlan();brain.stopSteering(owner.terrain);}
    }
    void event(int index){if(phase!=0)action[index]=1;}
    void stopFaunaCapture(){
        if(brain.fauna!=null)phase=0;
    }
    private boolean faunaFrame(ServerLevel level){
        // Fauna.plan may overwrite obs on any tick. Keep the open window's
        // start in next until all five controls have been applied.
        if(phase==5){
            float[] old=obs;obs=next;next=old;
        }
        if(!Vision.read(level,entity,next,brain.species,null))return false;
        for(float value:next)if(!Float.isFinite(value) || Math.abs(value)>100)return false;
        for(int ray=0;ray<120;ray+=8)if(next[ray]<0 || next[ray]>1.001f)return false;
        return next[123]>=0 && next[123]<=1 && Math.abs(next[126])<=1;
    }
    private boolean faunaWindow(Nano owner){
        var level=(ServerLevel)entity.level();
        if(!brain.fauna.controlling() || entity.isSpectator() || !level.isPositionEntityTicking(entity.blockPosition())
            || !Float.isFinite(entity.getYRot()) || !Float.isFinite(entity.getXRot()))return false;
        long now=level.getGameTime();
        if(phase>0 && (level!=last || now!=lastFaunaTick+1 || start.distanceToSqr(entity.position())>=64))phase=0;
        last=level;lastFaunaTick=now;
        if(phase==0 || phase==5){
            if(!faunaFrame(level))return false;
            if(phase==5)owner.sample(this,level);
            phase=0;start=entity.position();
            yaw=entity.getYRot();pitch=entity.getXRot();
            Arrays.fill(action,0);
            Brain.facing(action,yaw);
        }
        return true;
    }
    boolean tickFauna(Nano owner){
        if(!owner.collecting() || (brain.species!=Species.SHEEP && brain.species!=Species.PIG && brain.species!=Species.RABBIT))
            return brain.fauna.tick(owner,this);
        boolean ready=faunaWindow(owner);
        int jumps=brain.jumps;
        boolean owns=brain.fauna.tick(owner,this);
        Mob mob=brain.bot;
        if(!ready || !owns || !Float.isFinite(mob.zza) || !Float.isFinite(mob.xxa)
            || !Float.isFinite(mob.getYRot()) || !(Math.abs(mob.getXRot())<=90)){
            phase=0;
            return owns;
        }
        // Read control output before physics, never infer intent from displacement.
        if(mob.zza>0)action[0]+=.2f;
        if(mob.zza<0)action[1]+=.2f;
        if(mob.xxa>0)action[2]+=.2f;
        if(mob.xxa<0)action[3]+=.2f;
        if(mob.isJumping() || brain.jumps!=jumps)action[4]=1;
        if(mob.isShiftKeyDown())action[5]=1;
        if(mob.isSprinting() || mob.zza>0 && mob.getMoveControl().getSpeedModifier()>1)action[6]=1;
        action[7]=(float)Math.IEEEremainder((double)mob.getYRot()-yaw,360)/180;
        action[8]=(mob.getXRot()-pitch)/180;
        phase++;
        return true;
    }
    void tick(Nano owner) {
        ServerLevel level=(ServerLevel)entity.level();
        if(level!=last || entity.isSpectator() || !level.isPositionEntityTicking(entity.blockPosition())) {
            // Damage can arrive between entity load and the first AI tick.
            reset(owner);
            if(last!=null && level!=last && !player)brain.reset();
            owner.scheduler.cancel(ticket);last=level;return;
        }
        if(!player){
            brain.restoreHeading();brain.sensePain();brain.skills.targets();
            if(brain.digestAt>0)Meal.finish(brain,level);
            if(brain.interruptAlarm(level))untilDecision=0;
            // Never label native route movement as a JEPA action. A fresh
            // emergency also ends a recording window before the next decision.
            if(brain.checkRoute() || brain.navigating() && brain.urgent())phase=untilDecision=0;
        }
        if(phase>0 && player) {
            var key=((ServerPlayer)entity).getLastClientInput();
            if(key.forward())action[0]+=.2f;
            if(key.backward())action[1]+=.2f;
            if(key.left())action[2]+=.2f;
            if(key.right())action[3]+=.2f;
            if(key.jump())action[4]=1;
            if(key.shift())action[5]=1;
            if(key.sprint())action[6]=1;
            if(entity.isUsingItem())action[11]=1;
        }
        // Five-tick training pairs even when an animal thinks less often.
        boolean record=player || owner.collecting();
        if(!player && !schedule(owner,level,record))return;
        if(untilDecision==0 || (record && phase==5)) {
            long begin=System.nanoTime();
            if(!player)brain.prepareSight(untilDecision==0);
            boolean ready=player?Vision.read(level,entity,next)
                :Vision.read(level,entity,next,brain.species,brain.sight,rays,record?null:owner.spatial);
            if(!ready){reset(owner);return;}
            if(record && phase==5 && (player || !brain.skills.active() && !brain.navigating()) && start.distanceToSqr(entity.position())<64) {
                if(player) {
                    action[7]=(float)Math.IEEEremainder(entity.getYRot()-yaw,360)/180;
                    action[8]=(entity.getXRot()-pitch)/180;
                }
                owner.sample(this,level);
            }
            float[] old=obs;obs=next;next=old;
            phase=0;start=entity.position();
            yaw=entity.getYRot();pitch=entity.getXRot();
            if(untilDecision==0) {
                Arrays.fill(action,0);
                if(!player){
                    brain.decide(owner,level,obs,action,rays,depth);
                    // A threat or native task may have just appeared in this observation.
                    boolean urgentNow=brain.urgent();
                    // Clear a finished alert, but retain the next-tick near
                    // rescan for danger newly detected on this observation.
                    priority&=urgentNow;
                    if(urgentNow || brain.responsive())interval=brain.species.interval;
                }
                untilDecision=player?5:interval;
            } else {
                action[4]=action[7]=action[8]=action[10]=action[12]=0;
            }
            Brain.facing(action,yaw);
            if(!player)brain.sight.clear();
            owner.total.add(System.nanoTime()-begin);
        }
        if(!player)brain.move(owner,false);
        phase++;untilDecision--;
    }
}
