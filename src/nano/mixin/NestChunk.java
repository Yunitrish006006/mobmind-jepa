package nano.mixin;

import com.llamalad7.mixinextras.injector.ModifyReturnValue;
import nano.Nests;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

@Mixin(LevelChunk.class)
abstract class NestChunk {
    @ModifyReturnValue(method="setBlockState",at=@At("RETURN"))
    private BlockState jepaEggChange(BlockState old,BlockPos pos,BlockState next,int flags){
        Nests.changed((LevelChunk)(Object)this,pos,old,next);
        return old;
    }
}
