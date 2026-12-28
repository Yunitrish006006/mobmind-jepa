package nano.mixin;

import nano.Nano;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.animal.panda.Panda;
import net.minecraft.world.entity.item.ItemEntity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.*;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

// Vanilla can pick up a whole stack after serverAiStep. Managed pandas
// debit one item through Harvest instead, leaving player feeding untouched.
@Mixin(Panda.class)
abstract class LandPanda {
    @Inject(method="pickUpItem",at=@At("HEAD"),cancellable=true)
    private void jepaPickup(ServerLevel level,ItemEntity item,CallbackInfo ci){
        if(Nano.managed((Panda)(Object)this))ci.cancel();
    }
}
