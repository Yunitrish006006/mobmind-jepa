package nano.mixin;

import java.util.Optional;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

@Mixin(targets="net.minecraft.world.entity.Entity$Movement")
public interface MovementData {
    @Accessor("from") Vec3 jepaFrom();
    @Accessor("to") Vec3 jepaTo();
    @Accessor("axisDependentOriginalMovement") Optional<Vec3> jepaAxes();
}
