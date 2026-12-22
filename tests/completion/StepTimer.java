package nano.completion;

import nano.TaskProbe;
import net.minecraft.world.entity.LivingEntity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.*;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

// Bracket the caller so both vanilla execution and JEPA's cancellable hook are timed.
@Mixin(LivingEntity.class)
abstract class StepTimer {
    @Inject(method="aiStep",at=@At(value="INVOKE",target="Lnet/minecraft/world/entity/LivingEntity;serverAiStep()V"))
    private void beforeStep(CallbackInfo ci){TaskProbe.before(this);}

    @Inject(method="aiStep",at=@At(value="INVOKE",target="Lnet/minecraft/world/entity/LivingEntity;serverAiStep()V",
        shift=At.Shift.AFTER))
    private void afterStep(CallbackInfo ci){TaskProbe.after(this);}
}
