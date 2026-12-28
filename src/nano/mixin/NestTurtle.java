package nano.mixin;

import net.minecraft.world.entity.animal.turtle.Turtle;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Invoker;

@Mixin(Turtle.class)
public interface NestTurtle {
    @Invoker("setHasEgg") void jepaSetHasEgg(boolean value);
}
