package fixture.mixin;

import nano.FlatFloor;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

// Fault injection only in a disposable test mod. After the initial comparisons,
// perturb the prediction, leaving Minecraft and its collision classes untouched.
@Mixin(value=FlatFloor.class,remap=false)
abstract class FloorSampleFault {
    @Unique private int eligible;
    @Inject(method="step",at=@At("RETURN"),cancellable=true)
    private void perturb(CallbackInfoReturnable<Vec3> callback){
        Vec3 result=callback.getReturnValue();
        if(result!=null && ++eligible>1000)callback.setReturnValue(result.add(1e-9,0,0));
    }
}
