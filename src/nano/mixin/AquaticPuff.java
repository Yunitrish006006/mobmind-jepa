package nano.mixin;

import net.minecraft.world.entity.ai.targeting.TargetingConditions;
import net.minecraft.world.entity.animal.fish.Pufferfish;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

@Mixin(Pufferfish.class)
public interface AquaticPuff {
    @Accessor("TARGETING_CONDITIONS")
    static TargetingConditions jepaThreat(){throw new AssertionError();}
}
