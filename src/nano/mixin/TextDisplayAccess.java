package nano.mixin;

import net.minecraft.network.chat.Component;
import net.minecraft.world.entity.Display.TextDisplay;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Invoker;

@Mixin(TextDisplay.class)
public interface TextDisplayAccess {
    @Invoker("setBackgroundColor") void jepaBackground(int value);
    @Invoker("setFlags") void jepaFlags(byte value);
    @Invoker("setText") void jepaText(Component value);
}
