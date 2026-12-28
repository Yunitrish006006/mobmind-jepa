package nano.mixin;

import net.minecraft.world.entity.animal.squid.Squid;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

@Mixin(Squid.class)
public interface AquaticJet {
    @Accessor("movementVector") void jepaJet(Vec3 vector);
}
