package nano.mixin;

import nano.Nether;
import net.minecraft.world.entity.item.ItemEntity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.*;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(ItemEntity.class)
abstract class NetherMergeMixin {
    // Mixed stacks would either restore spent food or erase fresh food.
    @Inject(method="tryToMerge",at=@At("HEAD"),cancellable=true)
    private void jepaSeparate(ItemEntity other,CallbackInfo callback){
        if(Nether.spent((ItemEntity)(Object)this)!=Nether.spent(other))callback.cancel();
    }
}
