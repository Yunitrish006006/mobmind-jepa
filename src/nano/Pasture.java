package nano;

import com.mojang.serialization.Codec;
import com.mojang.serialization.DataResult;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import net.fabricmc.fabric.api.attachment.v1.*;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.DoublePlantBlock;
import net.minecraft.world.level.block.LevelEvent;
import net.minecraft.world.level.gamerules.GameRules;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.DoubleBlockHalf;

final class Pasture {
    static final int CAPACITY=FoodStock.CAPACITY;
    private static final Codec<FoodStock.Patch> PATCH=RecordCodecBuilder.create(i->i.group(
        Codec.LONG.fieldOf("pos").forGetter(FoodStock.Patch::pos),
        Codec.LONG.validate(t->t>=0?DataResult.success(t):DataResult.error(()->"Invalid food tick"))
            .fieldOf("tick").forGetter(FoodStock.Patch::tick),
        Codec.intRange(0,CAPACITY-1).fieldOf("left").forGetter(FoodStock.Patch::left)
    ).apply(i,FoodStock.Patch::new));
    private static final AttachmentType<FoodStock> STOCK=AttachmentRegistry.createPersistent(
        Identifier.fromNamespaceAndPath("mc_jepa_nano","pasture_v1"),
        PATCH.listOf(0,FoodStock.LIMIT).comapFlatMap(patches->{
            try{return DataResult.success(new FoodStock(patches));}
            catch(IllegalArgumentException e){return DataResult.error(e::getMessage);}
        },FoodStock::snapshot));

    // Register even when ecology is off so existing saves keep their data.
    static void init(){
        ServerTickEvents.END_LEVEL_TICK.register(level->{
            var target=(AttachmentTarget)level;
            var stock=target.getAttached(STOCK);
            if(stock!=null && stock.expire(level.getGameTime())){
                if(stock.empty())target.removeAttached(STOCK);
                else target.setAttached(STOCK,stock);
            }
        });
    }
    private static long key(BlockPos pos,BlockState state){
        // Both halves of tall grass and tall flowers draw from one plant.
        return state.getValueOrElse(DoublePlantBlock.HALF,DoubleBlockHalf.LOWER)==DoubleBlockHalf.UPPER
            ?pos.below().asLong():pos.asLong();
    }
    static boolean available(ServerLevel level,BlockPos pos,Species species,BlockState state){
        if(!species.food(state))return false;
        if(!Ecology.ENABLED)return true;
        var stock=((AttachmentTarget)level).getAttached(STOCK);
        return stock==null || stock.available(key(pos,state),level.getGameTime());
    }
    static int remaining(ServerLevel level,BlockPos pos,Species species){
        if(!level.isLoaded(pos))return 0;
        var state=level.getBlockState(pos);
        if(!species.food(state))return 0;
        if(!Ecology.ENABLED)return CAPACITY;
        var stock=((AttachmentTarget)level).getAttached(STOCK);
        return stock==null?CAPACITY:stock.remaining(key(pos,state),level.getGameTime());
    }
    // A meal can span several decisions. Replace only the vanilla moss
    // after the last paid bite, keeping the floor and the position's debt.
    static boolean stripMoss(ServerLevel level,BlockPos pos){
        if(!level.getGameRules().get(GameRules.MOB_GRIEFING))return false;
        var state=level.getBlockState(pos);
        if(!state.is(Blocks.MOSS_BLOCK) && !state.is(Blocks.PALE_MOSS_BLOCK))return false;
        if(!level.setBlockAndUpdate(pos,Blocks.DIRT.defaultBlockState()))return false;
        level.levelEvent(LevelEvent.PARTICLES_AND_SOUND_DESTROY_BLOCK,pos,Block.getId(state));
        return true;
    }
    static int consume(ServerLevel level,BlockPos pos,Species species,int requested){
        if(requested<=0 || !level.isLoaded(pos))return 0;
        var state=level.getBlockState(pos);
        if(!species.food(state))return 0;
        if(!Ecology.ENABLED)return Math.min(requested,CAPACITY);
        var target=(AttachmentTarget)level;
        var stock=target.getAttached(STOCK);
        if(stock==null)stock=new FoodStock();
        long patch=key(pos,state),now=level.getGameTime();
        int taken=stock.consume(patch,now,requested);
        if(taken>0){
            // Persist the debit before notifying neighbors. Replanting the
            // same position must not give the next animal a fresh patch.
            target.setAttached(STOCK,stock);
            if(stock.remaining(patch,now)==0 && level.getGameRules().get(GameRules.MOB_GRIEFING))
                ForageBlocks.deplete(level,pos,state,species);
        }
        return taken;
    }
}
