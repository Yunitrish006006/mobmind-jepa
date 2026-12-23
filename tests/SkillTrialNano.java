package fixture.mixin;

import java.util.Map;
import nano.Nano;
import net.minecraft.world.entity.LivingEntity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

// Read the actual server model and the current Actor observation.
@Mixin(value=Nano.class,remap=false)
public interface SkillTrialNano {
    @Accessor("instance")
    static Nano instance(){throw new AssertionError();}
    @Accessor("actors")
    Map<LivingEntity,?> actors();
}
