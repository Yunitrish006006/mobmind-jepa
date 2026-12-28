package nano.mixin;

import net.minecraft.world.entity.animal.feline.Ocelot;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Invoker;

@Mixin(Ocelot.class)
public interface LandOcelot {
    @Invoker("isTrusting") boolean jepaTrusting();
}
