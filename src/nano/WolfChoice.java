package nano;

import java.util.Arrays;
import nano.mixin.BreedPartner;
import net.minecraft.util.Mth;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.goal.WrappedGoal;
import net.minecraft.world.entity.animal.wolf.Wolf;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

// Experimental one-step utility for two already legal, non-emergency goals.
// Neither mode requests paths, starts a native goal or scores an ongoing task.
final class WolfChoice {
    static final boolean ENABLED="on".equals(System.getProperty("jepa.wolfSkills"));
    private static final boolean PROBE=ENABLED && "on".equals(System.getProperty("jepa.wolfProbe"));
    private final Model.State state=new Model.State();
    private final float[] action=new float[16];
    private long calls,probeRays,probeNs;
    private boolean followBlocked,breedBlocked;
    private double followScore,breedScore;

    private double score(Nano owner,Model model,Brain brain,Wolf wolf,LivingEntity target,float[] obs){
        double yaw=Math.toDegrees(Math.atan2(wolf.getZ()-target.getZ(),wolf.getX()-target.getX()))+90;
        Arrays.fill(action,0);
        action[0]=1;
        action[7]=Mth.wrapDegrees((float)yaw-wolf.getYRot())/180;
        action[8]=-wolf.getXRot()/180;
        Brain.facing(action,wolf.getYRot());
        long start=System.nanoTime();
        model.predict(state,obs,action);
        double value=(.35+.20*brain.mind.curiosity())*model.space(state.prediction)
                -brain.mind.aversion()*model.risk(state.prediction);
        owner.infer.add(System.nanoTime()-start);
        calls++;
        return value;
    }

    // A short eye-height ray stops at the first solid collision or the
    // target's horizontal range. It says nothing about detours or path cost.
    private static boolean blocked(Wolf wolf,LivingEntity target){
        Vec3 eye=wolf.getEyePosition();
        Vec3 delta=new Vec3(target.getX()-eye.x,0,target.getZ()-eye.z);
        if(delta.lengthSqr()>144)delta=delta.normalize().scale(12);
        var hit=wolf.level().clip(new ClipContext(eye,eye.add(delta),
            ClipContext.Block.COLLIDER,ClipContext.Fluid.NONE,wolf));
        return hit.getType()==HitResult.Type.BLOCK;
    }

    boolean preferMate(Nano owner,Brain brain,Wolf wolf,WrappedGoal breed,float[] obs){
        Model model=owner.model();
        if(model==null || !model.scored || owner.collecting() || !wolf.isTame()
            || !wolf.onGround() || wolf.isInWater() || wolf.isPassenger() || wolf.isOrderedToSit()
            || brain.urgent() || !(breed.getGoal() instanceof BreedPartner bound))return false;
        var leader=wolf.getOwner();
        var mate=bound.jepaPartner();
        if(leader==null || mate==null || !leader.isAlive() || !mate.isAlive()
            || leader.level()!=wolf.level() || mate.level()!=wolf.level())return false;
        followScore=score(owner,model,brain,wolf,leader,obs);
        breedScore=score(owner,model,brain,wolf,mate,obs);
        if(!Double.isFinite(followScore) || !Double.isFinite(breedScore))return false;
        if(PROBE){
            long start=System.nanoTime();
            followBlocked=blocked(wolf,leader);
            breedBlocked=blocked(wolf,mate);
            probeNs+=System.nanoTime()-start;
            probeRays+=2;
            if(followBlocked!=breedBlocked)return followBlocked;
        }
        return breedScore>followScore;
    }

    String info(){
        return " wolf_calls="+calls+" wolf_follow="+followScore+" wolf_breed="+breedScore
            +(PROBE?" wolf_rays="+probeRays+" wolf_probe_ns="+probeNs
                +" follow_blocked="+followBlocked+" breed_blocked="+breedBlocked:"");
    }
}
