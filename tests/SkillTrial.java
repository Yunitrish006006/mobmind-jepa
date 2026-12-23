package nano;

import nano.Goals.Goal;
import net.minecraft.world.entity.ai.goal.BreedGoal;
import net.minecraft.world.entity.ai.goal.FollowOwnerGoal;
import net.minecraft.world.entity.ai.goal.WrappedGoal;
import net.minecraft.world.entity.animal.wolf.Wolf;

// One first-choice episode per fresh wolf. No samples enter the training stream.
public final class SkillTrial {
    private final Wolf wolf;
    private final boolean preferBreed;
    private Goal first;
    private int start, end;
    private String reason="active", legal;
    private boolean success;

    public SkillTrial(Wolf wolf){
        this.wolf=wolf;
        preferBreed=wolf.entityTags().contains("candidate");
        // Both arms use the same fresh identity. Seed the subject before
        // starting its first goal, leaving the world's RNG untouched.
        var id=wolf.getUUID();
        wolf.getRandom().setSeed(id.getMostSignificantBits()^id.getLeastSignificantBits());
    }

    public WrappedGoal compete(Object auction,WrappedGoal original){
        Goals goals=(Goals)auction;
        // The two test options must both have passed Skills' native legality
        // checks. Never call canUse twice, or override a third winning goal.
        if(end!=0 || goals.best!=Goal.FOLLOW_OWNER || goals.runner!=Goal.BREED)return original;
        if(first==null)legal=goals.best+","+goals.runner;
        if(!preferBreed)return original;
        WrappedGoal breed=null;
        for(var w:((Managed)wolf).jepaActions().getAvailableGoals()){
            if(w.getGoal() instanceof BreedGoal){
                if(breed!=null)throw new IllegalStateException("Ambiguous breed goal");
                breed=w;
            }
        }
        if(breed==null)throw new IllegalStateException("Missing breed goal");
        goals.runner=goals.best;
        goals.second=goals.score;
        goals.best=Goal.BREED;
        goals.score++;
        return breed;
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
            success=wolf.getAge()>0 && !wolf.level().getEntitiesOfClass(Wolf.class,
                wolf.getBoundingBox().inflate(6),Wolf::isBaby).isEmpty();
            reason=success?"puppy":"ended_without_puppy";
        }else{
            var owner=wolf.getOwner();
            success=owner!=null && wolf.distanceToSqr(owner)<=4;
            reason=success?"reached_owner":"ended_far_from_owner";
        }
    }

    public String info(){
        return " legal="+legal+" selected="+first+" start_tick="+start+" end_tick="+end
            +" trial_tick="+wolf.tickCount+" success="+success+" reason="+reason;
    }
}
