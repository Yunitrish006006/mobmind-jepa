package nano.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import nano.Nests;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayerGameMode;
import net.minecraft.world.level.block.Blocks;
import org.spongepowered.asm.mixin.*;

@Mixin(ServerPlayerGameMode.class)
abstract class NestPlayerBreak {
    @Shadow protected ServerLevel level;
    @WrapMethod(method="destroyBlock")
    private boolean jepaMine(BlockPos pos,Operation<Boolean> original){
        return level.getBlockState(pos).is(Blocks.TURTLE_EGG)
            ?Nests.mine(level,pos,()->original.call(pos)):original.call(pos);
    }
}
