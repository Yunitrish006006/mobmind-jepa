package nano.mixin;

import nano.Nether;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.monster.piglin.Piglin;
import net.minecraft.world.item.ItemStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.*;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(Piglin.class)
abstract class NetherPiglinMixin {
    // Only Harvest may debit pork. Keep barter, armor and weapon pickups native.
    @Inject(method="wantsToPickUp",at=@At("HEAD"),cancellable=true)
    private void jepaFood(ServerLevel level,ItemStack stack,CallbackInfoReturnable<Boolean> result){
        if(Nether.meal((Piglin)(Object)this,stack))result.setReturnValue(false);
    }
}
