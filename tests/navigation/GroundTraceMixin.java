package nano.trace;

import nano.NavigationTrace;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.ai.navigation.GroundPathNavigation;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.level.Level;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.*;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(GroundPathNavigation.class)
abstract class GroundTraceMixin extends PathNavigation {
    protected GroundTraceMixin(Mob mob,Level level){super(mob,level);}
    @Inject(method="canUpdatePath",at=@At("RETURN"))
    private void gate(CallbackInfoReturnable<Boolean> ci){
        var row=NavigationTrace.get(mob);
        if(row!=null)row.gate(ci.getReturnValue());
    }
}
