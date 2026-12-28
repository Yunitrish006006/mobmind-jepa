package nano;

import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.block.*;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.DoubleBlockHalf;

// Called only for a paid final bite. Species.food also matches habitats
// (insects in grass, nectar in flowers, plankton in water) and building
// blocks such as hay bales. Only change the edible plants listed here.
final class ForageBlocks {
    private static BlockState replacement(ServerLevel level,BlockPos pos,BlockState state,Species species){
        switch(species.diet){
            case GRASS,HAY,GARDEN:
                if(state.is(Blocks.GRASS_BLOCK))return Blocks.DIRT.defaultBlockState();
                if(state.is(Blocks.SHORT_GRASS) || state.is(Blocks.TALL_GRASS))return Blocks.AIR.defaultBlockState();
                // Rabbits also eat ripe carrots.
                break;
            case BERRY:
                if(state.is(Blocks.SWEET_BERRY_BUSH))return state.setValue(SweetBerryBushBlock.AGE,1);
                if(state.is(Blocks.CAVE_VINES) || state.is(Blocks.CAVE_VINES_PLANT))
                    return state.setValue(CaveVines.BERRIES,false);
                return null;
            case SEAGRASS:
                return Blocks.WATER.defaultBlockState();
            case BAMBOO,CACTUS:
                // Never cut a supporting stem or dislodge a cactus flower.
                return level.getBlockState(pos.above()).isAir()?Blocks.AIR.defaultBlockState():null;
            case MUSHROOM,CRIMSON,WARPED:
                if(state.is(Blocks.RED_MUSHROOM) || state.is(Blocks.BROWN_MUSHROOM)
                    || state.is(Blocks.CRIMSON_ROOTS) || state.is(Blocks.CRIMSON_FUNGUS)
                    || state.is(Blocks.WARPED_FUNGUS))return Blocks.AIR.defaultBlockState();
                return null;
            case ROOT,CROP:
                break;
            default:
                return null;
        }
        if(state.is(Blocks.WHEAT) || state.is(Blocks.CARROTS) || state.is(Blocks.POTATOES) || state.is(Blocks.BEETROOTS))
            return ((CropBlock)state.getBlock()).getStateForAge(0);
        return null;
    }
    static void deplete(ServerLevel level,BlockPos pos,BlockState state,Species species){
        BlockState next=replacement(level,pos,state,species);
        if(next==null || level.getBlockState(pos)!=state)return;
        if(state.is(Blocks.TALL_GRASS) || state.is(Blocks.TALL_SEAGRASS)){
            boolean upper=state.getValue(DoublePlantBlock.HALF)==DoubleBlockHalf.UPPER;
            BlockPos other=upper?pos.below():pos.above();
            var partner=level.getBlockState(other);
            if(!partner.is(state.getBlock()) || partner.getValue(DoublePlantBlock.HALF)==state.getValue(DoublePlantBlock.HALF))return;
            // Suppress shape propagation for the first half so vanilla
            // can't break its partner and produce loot before we replace it.
            if(!level.setBlock(other,next,Block.UPDATE_ALL|Block.UPDATE_KNOWN_SHAPE))return;
        }
        if(level.setBlockAndUpdate(pos,next))
            level.levelEvent(LevelEvent.PARTICLES_AND_SOUND_DESTROY_BLOCK,pos,Block.getId(state));
    }
}
