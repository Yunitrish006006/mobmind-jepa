package nano.mixin;

import nano.Nano;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.AgeableMob;
import net.minecraft.world.entity.animal.Animal;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.*;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

// Preserve vanilla breeding and give its newborn a lineage before ENTITY_LOAD.
@Mixin(Animal.class)
abstract class BirthMixin {
    @Inject(method="finalizeSpawnChildFromBreeding",at=@At("HEAD"))
    private void inherit(ServerLevel level,Animal mate,AgeableMob child,CallbackInfo ci){
        Nano.inherit((Animal)(Object)this,mate,child);
    }
}
