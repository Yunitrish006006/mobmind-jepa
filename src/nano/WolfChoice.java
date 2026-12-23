package nano;

import java.util.Arrays;
import nano.mixin.BreedPartner;
import net.minecraft.util.Mth;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.goal.WrappedGoal;
import net.minecraft.world.entity.animal.wolf.Wolf;

// Experimental one-step utility for two already legal, non-emergency goals.
// Never search the world, start a native goal or score an ongoing task here.
final class WolfChoice {
    static final boolean ENABLED="on".equals(System.getProperty("jepa.wolfSkills"));
    private final Model.State state=new Model.State();
    private final float[] action=new float[16];
    private long calls;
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
        return Double.isFinite(followScore) && Double.isFinite(breedScore) && breedScore>followScore;
    }

    String info(){
        return " wolf_calls="+calls+" wolf_follow="+followScore+" wolf_breed="+breedScore;
    }
}
