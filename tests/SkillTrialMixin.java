package fixture.mixin;

import nano.SkillTrial;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.ai.goal.WrappedGoal;
import net.minecraft.world.entity.animal.wolf.Wolf;
import org.spongepowered.asm.mixin.*;
import org.spongepowered.asm.mixin.injection.*;
import org.spongepowered.asm.mixin.injection.callback.*;

// Installed only in the disposable skill lab. Observe the actual auction and
// wrapped goal after Skills.select has finished starting/stopping native AI.
@Mixin(targets="nano.Skills",remap=false)
abstract class SkillTrialMixin {
    @Shadow @Final private Mob mob;
    @Shadow private WrappedGoal candidate;
    @Shadow private WrappedGoal current;
    @Shadow abstract String info();
    @Unique private SkillTrial trial;

    @Inject(method="animalOrDoor",at=@At("RETURN"))
    private void competeInTrial(@Coerce Object goals,CallbackInfo ci){
        if(mob instanceof Wolf wolf && mob.entityTags().contains("trial")){
            if(trial==null)trial=new SkillTrial(wolf);
            candidate=trial.compete(goals,candidate);
        }
    }

    @Inject(method="tick",at=@At("RETURN"))
    private void observeNavigation(CallbackInfo ci){
        if(trial!=null)trial.navigation();
    }

    @Inject(method="select",at=@At("RETURN"))
    private void observeSelection(@Coerce Object chosen,CallbackInfo ci){
        if(trial!=null){
            trial.selected(chosen,current);
            if(trial.needCount())trial.snapshot(info());
        }
    }

    @Inject(method="info",at=@At("RETURN"),cancellable=true)
    private void reportTrial(CallbackInfoReturnable<String> cir){
        if(trial!=null)cir.setReturnValue(cir.getReturnValue()+trial.info());
    }
}
