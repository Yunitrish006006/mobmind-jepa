package nano.mixin;

import java.util.Optional;
import net.minecraft.world.level.chunk.storage.SectionStorage;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Invoker;

@Mixin(SectionStorage.class)
public interface SectionLookup<R> {
    @Invoker("getOrLoad") Optional<R> jepaSection(long key);
}
