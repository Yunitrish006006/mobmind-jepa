package nano.mixin;

import nano.Managed;
import nano.Nano;
import net.minecraft.world.entity.Mob;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.ai.goal.GoalSelector;
import org.spongepowered.asm.mixin.*;
import org.spongepowered.asm.mixin.injection.*;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(Mob.class)
abstract class MobMixin implements Managed {
    @Shadow @Final protected GoalSelector goalSelector;
    @Shadow @Final protected GoalSelector targetSelector;
    @Shadow protected abstract void customServerAiStep(ServerLevel level);
    public GoalSelector jepaActions(){return goalSelector;}
    public GoalSelector jepaTargets(){return targetSelector;}
    public void jepaCustomStep(ServerLevel level){customServerAiStep(level);}
    @Unique private boolean jepaNew;
    public void jepaMarkNew(){jepaNew=true;}
    public boolean jepaTakeNew(){boolean value=jepaNew;jepaNew=false;return value;}
    public void jepaStopGoals(){
        for(var g:goalSelector.getAvailableGoals())if(g.isRunning())g.stop();
        for(var g:targetSelector.getAvailableGoals())if(g.isRunning())g.stop();
    }
    @Inject(method="serverAiStep",at=@At("HEAD"),cancellable=true)
    private void jepaDecide(CallbackInfo callback){
        if(Nano.drive((Mob)(Object)this))callback.cancel();
    }
}
