package nano.mixin;

import nano.Census;
import nano.Managed;
import nano.Nano;
import net.minecraft.world.DifficultyInstance;
import net.minecraft.world.entity.*;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.ai.goal.GoalSelector;
import org.spongepowered.asm.mixin.*;
import org.spongepowered.asm.mixin.injection.*;
import org.spongepowered.asm.mixin.injection.callback.*;

@Mixin(Mob.class)
abstract class MobMixin implements Managed,Census.Marked {
    @Shadow @Final protected GoalSelector goalSelector;
    @Shadow @Final protected GoalSelector targetSelector;
    @Shadow protected abstract void customServerAiStep(ServerLevel level);
    public GoalSelector jepaActions(){return goalSelector;}
    public GoalSelector jepaTargets(){return targetSelector;}
    public void jepaCustomStep(ServerLevel level){customServerAiStep(level);}
    @Unique private Census.Event jepaEvent;
    public void jepaMarkEvent(Census.Event event){jepaEvent=event;}
    public Census.Event jepaTakeEvent(){
        Census.Event event=jepaEvent;
        jepaEvent=null;
        return event;
    }
    @Inject(method="finalizeSpawn",at=@At("HEAD"))
    private void jepaNatural(ServerLevelAccessor level,DifficultyInstance difficulty,EntitySpawnReason reason,
                             SpawnGroupData data,CallbackInfoReturnable<SpawnGroupData> result){
        if(reason==EntitySpawnReason.NATURAL || reason==EntitySpawnReason.CHUNK_GENERATION)
            Census.mark((Mob)(Object)this,Census.Event.NATURAL);
    }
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
