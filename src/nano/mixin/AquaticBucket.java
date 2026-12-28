package nano.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.*;
import nano.Aquatic;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.world.entity.Bucketable;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.item.ItemStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.*;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(Bucketable.class)
public interface AquaticBucket {
    @WrapOperation(method="bucketMobPickup",at=@At(value="INVOKE",
        target="Lnet/minecraft/world/entity/Bucketable;saveToBucketTag(Lnet/minecraft/world/item/ItemStack;)V"))
    private static void jepaCatch(Bucketable creature,ItemStack bucket,Operation<Void> vanilla){
        vanilla.call(creature,bucket);
        if(creature instanceof Mob mob)Aquatic.pickup(mob,bucket);
    }

    @Inject(method="loadDefaultDataFromBucketTag",at=@At("RETURN"))
    private static void jepaRelease(Mob mob,CompoundTag tag,CallbackInfo ci){
        Aquatic.release(mob,tag);
    }
}
