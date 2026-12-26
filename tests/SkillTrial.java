package nano;

import fixture.mixin.SkillTrialNano;
import fixture.mixin.SkillTrialPartner;
import java.util.Arrays;
import nano.Goals.Goal;
import net.minecraft.util.Mth;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.goal.BreedGoal;
import net.minecraft.world.entity.ai.goal.FollowOwnerGoal;
import net.minecraft.world.entity.ai.goal.WrappedGoal;
import net.minecraft.world.entity.animal.wolf.Wolf;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

// One first-choice episode per fresh wolf. No samples enter the training stream.
public final class SkillTrial {
    private final Wolf wolf;
    private Goal first;
    private int puppies, runtimeCalls=-1;

    public boolean needCount(){
        return end!=0 && runtimeCalls<0 && wolf.entityTags().contains("runtime");
    }

    public void snapshot(String detail){
        for(String field:detail.split(" "))
            if(field.startsWith("wolf_calls="))runtimeCalls=Integer.parseInt(field.substring(11));
    }
    private int start, end, calls, observation, firstPath=-1;
    private String reason="active", legal;
    private boolean success, grounded, pathDone;
    private long version;
    private float followTurn, breedTurn;
    private Score follow, breed;
    private String initial="";
    private LivingEntity ownerTarget,mateTarget;
    private boolean preferBreed;

    // Test-only ablation. Mirror the two collision probes without using a
    // prediction, scene tag, route or outcome. Native priority breaks ties.
    private boolean blocked(LivingEntity target){
        Vec3 eye=wolf.getEyePosition();
        Vec3 delta=new Vec3(target.getX()-eye.x,0,target.getZ()-eye.z);
        if(delta.lengthSqr()>144)delta=delta.normalize().scale(12);
        return wolf.level().clip(new ClipContext(eye,eye.add(delta),
            ClipContext.Block.COLLIDER,ClipContext.Fluid.NONE,wolf)).getType()==HitResult.Type.BLOCK;
    }

    private static String position(LivingEntity e){
        return e.getX()+","+e.getY()+","+e.getZ();
    }

    private void capture(Actor actor,LivingEntity owner,LivingEntity mate){
        ownerTarget=owner;
        mateTarget=mate;
        var n=Lineages.body(wolf);
        initial=" subject="+wolf.getUUID()+" owner_id="+owner.getUUID()+" mate_id="+mate.getUUID()
            +" origin="+position(wolf)+" yaw="+wolf.getYRot()+" pitch="+wolf.getXRot()
            +" owner_start="+position(owner)+" mate_start="+position(mate)
            +" start_health="+wolf.getHealth()+" start_hunger="+n.hunger()+" start_fatigue="+n.fatigue()
            +" start_mind="+actor.brain.mind.hashCode();
        if(wolf.entityTags().contains("sight")){
            boolean ownerHit=blocked(owner),mateHit=blocked(mate);
            initial+=" follow_blocked="+ownerHit+" breed_blocked="+mateHit;
            preferBreed=ownerHit && !mateHit;
        }
    }

    public SkillTrial(Wolf wolf){
        this.wolf=wolf;
        var id=wolf.getUUID();
        wolf.getRandom().setSeed(id.getMostSignificantBits()^id.getLeastSignificantBits());
    }

    // Only the direction already bound to a legal native action is needed.
    // No scene label, target distance, path query or second canUse().
    private float turn(LivingEntity target){
        double yaw=Math.toDegrees(Math.atan2(wolf.getZ()-target.getZ(),wolf.getX()-target.getX()))+90;
        return Mth.wrapDegrees((float)yaw-wolf.getYRot())/180;
    }

    private record Score(float space,float risk,double utility){
        String info(String key){
            return " "+key+"_space="+space+" "+key+"_risk="+risk+" "+key+"_utility="+utility;
        }
    }
    private Score predict(Model model,Actor actor,float turn){
        float[] action=new float[16];
        action[0]=1;
        action[7]=turn;
        action[8]=-wolf.getXRot()/180;
        Brain.facing(action,wolf.getYRot());
        Model.State state=new Model.State();
        model.predict(state,actor.obs,action);
        calls++;
        var mind=actor.brain.mind;
        float space=model.space(state.prediction),risk=model.risk(state.prediction);
        // Same one-step utility as Planner. Native priority breaks exact ties.
        double value=(.35+.20*mind.curiosity())*space-mind.aversion()*risk;
        if(!Double.isFinite(value))throw new IllegalStateException("Invalid skill prediction");
        return new Score(space,risk,value);
    }

    public WrappedGoal compete(Object auction,WrappedGoal original){
        Goals goals=(Goals)auction;
        if(end!=0 || goals.best!=Goal.FOLLOW_OWNER || goals.runner!=Goal.BREED)return original;
        if(first==Goal.FOLLOW_OWNER)return original;
        WrappedGoal partner=null;
        for(var w:((Managed)wolf).jepaActions().getAvailableGoals()){
            if(w.getGoal() instanceof BreedGoal){
                if(partner!=null)throw new IllegalStateException("Ambiguous breed goal");
                partner=w;
            }
        }
        if(partner==null)throw new IllegalStateException("Missing breed goal");
        if(first==null){
            var nano=SkillTrialNano.instance();
            var actor=(Actor)((SkillTrialNano)(Object)nano).actors().get(wolf);
            if(actor.brain.urgent())return original;
            legal=goals.best+","+goals.runner;
            observation=Arrays.hashCode(actor.obs);
            grounded=wolf.onGround();
            followTurn=turn(wolf.getOwner());
            breedTurn=turn(((SkillTrialPartner)partner.getGoal()).partner());
            if(wolf.entityTags().contains("transfer"))
                capture(actor,wolf.getOwner(),((SkillTrialPartner)partner.getGoal()).partner());
            if(wolf.entityTags().contains("model")){
                Model model=nano.model();
                if(model==null || !model.scored)throw new IllegalStateException("Missing scored model");
                version=model.version;
                follow=predict(model,actor,followTurn);
                breed=predict(model,actor,breedTurn);
                if(breed.utility<=follow.utility)return original;
            }else if(!preferBreed && !wolf.entityTags().contains("breed"))return original;
        }
        // In runtime mode this fixture only observes the production auction.
        if(wolf.entityTags().contains("runtime"))return original;
        // Keep the first choice only while it remains legal against the same
        // alternative. Otherwise the unmodified auction, including FLEE, wins.
        goals.runner=goals.best;
        goals.second=goals.score;
        goals.best=Goal.BREED;
        goals.score++;
        return partner;
    }

    public void navigation(){
        if(end!=0 || first==null)return;
        var nav=wolf.getNavigation();
        if(nav.getPath()!=null && firstPath<0)firstPath=wolf.tickCount-start;
        pathDone=nav.isDone();
    }

    public void selected(Object chosen,WrappedGoal current){
        if(end!=0)return;
        if(first==null){
            first=(Goal)chosen;
            start=wolf.tickCount;
            if(legal==null || current==null || !current.isRunning()
                    || !(first==Goal.BREED && current.getGoal() instanceof BreedGoal
                      || first==Goal.FOLLOW_OWNER && current.getGoal() instanceof FollowOwnerGoal))
                throw new IllegalStateException("Invalid trial start "+first+" legal="+legal);
        }
        if(first==chosen)return;
        end=wolf.tickCount;
        if(chosen==Goal.FLEE)reason="flee";
        else if(first==Goal.BREED){
            puppies=wolf.level().getEntitiesOfClass(Wolf.class,
                wolf.getBoundingBox().inflate(6),Wolf::isBaby).size();
            success=wolf.getAge()>0 && puppies==1;
            reason=success?"puppy":"ended_without_puppy";
        }else{
            var owner=wolf.getOwner();
            success=owner!=null && wolf.distanceToSqr(owner)<=4;
            reason=success?"reached_owner":"ended_far_from_owner";
        }
    }

    public String info(){
        return " legal="+legal+" selected="+first+" start_tick="+start+" end_tick="+end
            +" puppies="+puppies+" end_calls="+runtimeCalls+" trial_tick="+wolf.tickCount+" success="+success+" reason="+reason
            +" observation="+observation+" grounded="+grounded+" first_path="+firstPath
            +" path_done="+pathDone+" parity="+((start+wolf.getId())&1)
            +" follow_turn="+followTurn+" breed_turn="+breedTurn
            +" model_calls="+calls+" trial_version="+version
            +initial+(ownerTarget==null?"":" owner_now="+position(ownerTarget)+" mate_now="+position(mateTarget))
            +(follow==null?"":follow.info("follow")+breed.info("breed"));
    }
}
