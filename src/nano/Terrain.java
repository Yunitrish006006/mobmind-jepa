package nano;

import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.Mob;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;

// Server-thread only. Reuse the classification of immutable states, never a
// position, world, mob, or context-sensitive collision shape.
final class Terrain {
    private static final int SIZE=256;
    private static final byte UNKNOWN=0, AIR=1, SOLID=2;
    private final BlockState[] keys=new BlockState[SIZE];
    private final byte[] kinds=new byte[SIZE];
    private final BlockPos.MutableBlockPos pos=new BlockPos.MutableBlockPos();
    private long hits,misses,pathHits,pathMisses;
    private long columnHits,columnMisses,columnFallbacks,columnChecks;
    long paths,steers,completed,aborts;
    boolean search="on".equals(System.getProperty("jepa.search"));
    boolean enabled="on".equals(System.getProperty("jepa.navigation"));

    void select(boolean on){
        if(enabled==on)return;
        enabled=on;
        java.util.Arrays.fill(keys,null);
    }
    String stats(){
        return " navigation="+(enabled?"on":"off")+" nav_paths="+paths+" nav_steers="+steers
            +" nav_completed="+completed+" nav_aborts="+aborts+" terrain_hits="+hits+" terrain_misses="+misses
            +" search="+(search?"on":"off")+" path_hits="+pathHits+" path_misses="+pathMisses
            +" path_column_hits="+columnHits+" path_column_misses="+columnMisses
            +" path_column_fallbacks="+columnFallbacks+" path_column_checks="+columnChecks;
    }

    private byte classify(BlockState state){
        int slot=System.identityHashCode(state)&(SIZE-1);
        if(keys[slot]==state){hits++;return kinds[slot];}
        misses++;
        keys[slot]=state;
        return kinds[slot]=kind(state);
    }

    static boolean known(BlockState state){return kind(state)!=UNKNOWN;}
    private static byte kind(BlockState state){
        var block=state.getBlock();
        if(block==Blocks.AIR || block==Blocks.CAVE_AIR)return AIR;
        if(block==Blocks.STONE || block==Blocks.DIRT || block==Blocks.GRASS_BLOCK
            || block==Blocks.COBBLESTONE || block==Blocks.OAK_PLANKS || block==Blocks.GLASS
            || block==Blocks.DEEPSLATE || block==Blocks.BEDROCK)return SOLID;
        return UNKNOWN;
    }

    boolean moveTo(Mob mob,double x,double y,double z,double pace,boolean exact){
        var nav=mob.getNavigation();
        paths++;
        if(!search)return exact?nav.moveTo(x,y,z,0,pace):nav.moveTo(x,y,z,pace);
        var cache=((ServerLevel)mob.level()).getPathTypeCache();
        var memo=((PathMemo.Access)cache).jepaMemo();
        boolean entered=memo.enter();
        try{
            return exact?nav.moveTo(x,y,z,0,pace):nav.moveTo(x,y,z,pace);
        }finally{
            if(entered){
                pathHits+=memo.hits;
                pathMisses+=memo.misses;
                columnHits+=memo.columnHits;
                columnMisses+=memo.columnMisses;
                columnFallbacks+=memo.fallbacks;
                columnChecks+=memo.checks;
                memo.exit();
            }
        }
    }

    boolean column(ServerLevel level,int x,int y,int z,boolean wall){
        if(!level.isInsideBuildHeight(y-1) || !level.isInsideBuildHeight(y+1)
            || !level.getWorldBorder().isWithinBounds(pos.set(x,y,z)))return false;
        var chunk=level.getChunkSource().getChunkNow(x>>4,z>>4);
        if(chunk==null)return false;
        byte expect=wall?SOLID:AIR;
        return classify(chunk.getBlockState(pos.set(x,y-1,z)))==SOLID
            && classify(chunk.getBlockState(pos.set(x,y,z)))==expect
            && classify(chunk.getBlockState(pos.set(x,y+1,z)))==expect;
    }
}
