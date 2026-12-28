package nano.mixin;

import nano.Nano;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.ai.goal.EatBlockGoal;
import net.minecraft.world.entity.animal.bee.Bee;
import net.minecraft.world.entity.animal.fox.Fox;
import net.minecraft.world.entity.animal.rabbit.Rabbit;
import org.spongepowered.asm.mixin.*;
import org.spongepowered.asm.mixin.injection.*;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

// Do not run a second native harvest on top of the finite pasture. All four
// mobs remain entirely vanilla when not managed (including ecology off).
@Mixin(EatBlockGoal.class)
abstract class GrazingMixin {
    @Shadow @Final private Mob mob;
    @Inject(method="canUse",at=@At("HEAD"),cancellable=true)
    private void graze(CallbackInfoReturnable<Boolean> ci){if(Nano.managed(mob))ci.setReturnValue(false);}
}

@Mixin(targets="net.minecraft.world.entity.animal.rabbit.Rabbit$RaidGardenGoal")
abstract class GardenMixin {
    @Shadow @Final private Rabbit rabbit;
    @Inject(method="canUse",at=@At("HEAD"),cancellable=true)
    private void raid(CallbackInfoReturnable<Boolean> ci){if(Nano.managed(rabbit))ci.setReturnValue(false);}
}

@Mixin(Fox.FoxEatBerriesGoal.class)
abstract class BerryMixin {
    @Shadow @Final Fox this$0;
    @Inject(method="canUse",at=@At("HEAD"),cancellable=true)
    private void pick(CallbackInfoReturnable<Boolean> ci){if(Nano.managed(this$0))ci.setReturnValue(false);}
}

@Mixin(targets="net.minecraft.world.entity.animal.bee.Bee$BeePollinateGoal")
abstract class PollinationMixin {
    @Shadow @Final Bee this$0;
    @Inject(method="canBeeUse",at=@At("HEAD"),cancellable=true)
    private void collect(CallbackInfoReturnable<Boolean> ci){if(Nano.managed(this$0))ci.setReturnValue(false);}
}
