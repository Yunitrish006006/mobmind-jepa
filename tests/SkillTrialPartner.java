package fixture.mixin;

import net.minecraft.world.entity.ai.goal.BreedGoal;
import net.minecraft.world.entity.animal.Animal;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

@Mixin(value=BreedGoal.class,remap=false)
public interface SkillTrialPartner {
    @Accessor("partner")
    Animal partner();
}
