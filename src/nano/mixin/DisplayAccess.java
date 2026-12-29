package nano.mixin;

import net.minecraft.util.Brightness;
import net.minecraft.world.entity.Display;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Invoker;

@Mixin(Display.class)
public interface DisplayAccess {
    @Invoker("setBillboardConstraints") void jepaBillboard(Display.BillboardConstraints value);
    @Invoker("setBrightnessOverride") void jepaBrightness(Brightness value);
}
