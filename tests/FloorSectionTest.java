package nano;

import java.util.List;
import net.minecraft.SharedConstants;
import net.minecraft.server.Bootstrap;
import net.minecraft.world.level.EmptyBlockGetter;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.chunk.PalettedContainer;
import net.minecraft.world.level.chunk.Strategy;

// Exercise the server jar's actual palette and block shapes without a world.
public final class FloorSectionTest {
    private static void check(int x,int y,int z){
        var floor=new FlatFloor();
        var section=new LevelChunkSection(new PalettedContainer<>(Blocks.AIR.defaultBlockState(),
            Strategy.createForBlockStates(Block.BLOCK_STATE_REGISTRY)),null);
        var level=EmptyBlockGetter.INSTANCE;
        assert floor.sectionColumns(level,section,x,x+2,y,y+2,z,z+2,false);
        assert !floor.sectionColumns(level,section,x,x+2,y,y+2,z,z+2,true);
        for(int i=x;i<=x+2;i++)for(int j=z;j<=z+2;j++)
            section.setBlockState(i&15,y&15,j&15,Blocks.STONE.defaultBlockState());
        assert floor.sectionColumns(level,section,x,x+2,y,y+2,z,z+2,true);
        assert !floor.sectionColumns(level,section,x,x+2,y,y+2,z,z+2,false);

        // Every cell, including both endpoints, must see same-tick edits.
        for(int i=x;i<=x+2;i++)for(int j=z;j<=z+2;j++){
            for(var block:List.of(Blocks.AIR,Blocks.OAK_SLAB,Blocks.GOLD_BLOCK)){
                section.setBlockState(i&15,y&15,j&15,block.defaultBlockState());
                assert !floor.sectionColumns(level,section,x,x+2,y,y+2,z,z+2,true);
                assert floor.sectionColumns(level,section,x,x+2,y+1,y+2,z,z+2,false);
            }
            section.setBlockState(i&15,y&15,j&15,Blocks.GLASS.defaultBlockState());
            assert floor.sectionColumns(level,section,x,x+2,y,y+2,z,z+2,true);
            for(int k=y+1;k<=y+2;k++){
                for(var block:List.of(Blocks.WATER,Blocks.FIRE,Blocks.COBWEB,Blocks.STONE,Blocks.VOID_AIR)){
                    section.setBlockState(i&15,k&15,j&15,block.defaultBlockState());
                    assert !floor.sectionColumns(level,section,x,x+2,y,y+2,z,z+2,true);
                    assert !floor.sectionColumns(level,section,x,x+2,y+1,y+2,z,z+2,false);
                }
                section.setBlockState(i&15,k&15,j&15,Blocks.CAVE_AIR.defaultBlockState());
                assert floor.sectionColumns(level,section,x,x+2,y,y+2,z,z+2,true);
                assert floor.sectionColumns(level,section,x,x+2,y+1,y+2,z,z+2,false);
            }
        }
    }

    public static void main(String[] args){
        SharedConstants.tryDetectVersion();
        Bootstrap.bootStrap();
        check(-16,189,13);
        check(29,-16,-3);
        check(-19,-3,-32);
        System.out.println("Flat floor section bounds and live edits passed");
    }
}
