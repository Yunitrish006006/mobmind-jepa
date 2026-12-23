package nano.mixin;

import net.minecraft.world.entity.ai.goal.BreedGoal;
import net.minecraft.world.entity.animal.Animal;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

// Read only after BreedGoal.canUse has selected a legal partner.
@Mixin(BreedGoal.class)
public interface BreedPartner {
    @Accessor("partner") Animal jepaPartner();
}
