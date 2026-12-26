package steady.mixin;

import java.util.function.BooleanSupplier;
import nano.SteadyProbe;
import net.minecraft.server.MinecraftServer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

// Fabric START_SERVER_TICK is just before tickChildren, not tickServer entry.
@Mixin(value=MinecraftServer.class,remap=false)
abstract class SteadyStart {
    @Inject(method="tickServer",at=@At("HEAD"))
    private void startSteadyTick(BooleanSupplier keepTicking,CallbackInfo ci){
        SteadyProbe.startTick();
    }
}
