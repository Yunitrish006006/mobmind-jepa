package nano.mixin;

import com.llamalad7.mixinextras.injector.ModifyExpressionValue;
import nano.Transitions;
import net.minecraft.world.entity.monster.cubemob.AbstractCubeMob;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;

// Observe vanilla's one random draw per split without consuming a second roll.
@Mixin(AbstractCubeMob.class)
abstract class TransitionSplitMixin implements Transitions.Split {
    @Unique private int jepaRemaining;

    @ModifyExpressionValue(method="remove",at=@At(value="INVOKE",
        target="Lnet/minecraft/world/entity/monster/cubemob/AbstractCubeMob;getSplitCount()I"))
    private int jepaCount(int count){
        jepaRemaining=count;
        return count;
    }
    public int jepaTakeRemaining(){return jepaRemaining--;}
}
