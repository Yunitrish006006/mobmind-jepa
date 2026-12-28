package nano.mixin;

import com.llamalad7.mixinextras.injector.ModifyExpressionValue;
import nano.Nether;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.item.ItemEntity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

@Mixin(LivingEntity.class)
abstract class NetherLootMixin {
    // Observe only the death table output, never inventory or equipment drops.
    @ModifyExpressionValue(method="lambda$dropFromLootTable$0",at=@At(value="INVOKE",target=
        "Lnet/minecraft/world/entity/LivingEntity;spawnAtLocation(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/entity/item/ItemEntity;"))
    private ItemEntity jepaDrop(ItemEntity drop){
        Nether.loot((LivingEntity)(Object)this,drop);
        return drop;
    }
}
