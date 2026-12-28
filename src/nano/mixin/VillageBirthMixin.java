package nano.mixin;

import com.llamalad7.mixinextras.injector.ModifyExpressionValue;
import nano.Census;
import nano.VillageLife;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.ai.behavior.VillagerMakeLove;
import net.minecraft.world.entity.npc.villager.Villager;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(VillagerMakeLove.class)
abstract class VillageBirthMixin {
    @ModifyExpressionValue(method="isBreedingPossible",at=@At(value="INVOKE",target=
        "Lnet/minecraft/world/entity/npc/villager/Villager;canBreed()Z"))
    private boolean jepaEligible(boolean eligible,Villager parent){
        return eligible && VillageLife.allowed(parent);
    }

    @Inject(method="tryToGiveBirth",at=@At("HEAD"))
    private void jepaMeal(ServerLevel level,Villager parent,Villager mate,CallbackInfo ci){
        VillageLife.digested(parent);
        VillageLife.digested(mate);
    }

    @ModifyExpressionValue(method="breed",at=@At(value="INVOKE",target=
        "Lnet/minecraft/world/entity/npc/villager/Villager;getBreedOffspring(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/AgeableMob;)Lnet/minecraft/world/entity/npc/villager/Villager;"))
    private Villager jepaChild(Villager child,ServerLevel level,Villager parent,Villager mate){
        Census.mark(child,Census.Event.BIRTH);
        VillageLife.inherit(parent,mate,child);
        return child;
    }
}
