package nano;

import java.util.Locale;
import net.minecraft.world.entity.*;
import net.minecraft.world.entity.ambient.Bat;
import net.minecraft.world.entity.monster.cubemob.Slime;
import net.minecraft.world.Difficulty;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.CropBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.server.level.ServerLevel;

// Stable wire codes, independent of enum declaration order. Source 1 is a player.
enum Species {
    VILLAGER(EntityTypes.VILLAGER,0,15,32,5,5,.15f,2,2),
    COW(EntityTypes.COW,2,9,4,1,10,.14f,3,2),
    WOLF(EntityTypes.WOLF,3,15,16,3,5,.20f,3,3),
    ZOMBIE(EntityTypes.ZOMBIE,4,9,8,2,10,.13f,1,1),
    SLIME(EntityTypes.SLIME,5,5,2,1,20,.15f,1,2),
    BAT(EntityTypes.BAT,6,9,6,2,5,.19f,2,3);

    final EntityType<? extends Mob> type;
    final int source,rays,memory,depth,interval,metabolism,effort;
    final float speed;
    Species(EntityType<? extends Mob> type,int source,int rays,int memory,int depth,int interval,float speed,int metabolism,int effort) {
        this.type=type;this.source=source;this.rays=rays;this.memory=memory;
        this.depth=depth;this.interval=interval;this.speed=speed;
        this.metabolism=metabolism;this.effort=effort;
    }
    String id(){return name().toLowerCase(Locale.ROOT);}
    static Species of(Entity e){
        for(Species s:values())if(s.type==e.getType())return s;
        return null;
    }
    boolean fears(EntityType<?> other){
        return (this==COW && other==EntityTypes.WOLF)
            || (this==VILLAGER && other==EntityTypes.ZOMBIE);
    }
    boolean hunts(EntityType<?> other){
        return (this==WOLF && (other==EntityTypes.COW || other==EntityTypes.SHEEP))
            || (this==ZOMBIE && other==EntityTypes.VILLAGER);
    }
    boolean follows(EntityType<?> other){
        return (this==COW || this==WOLF) && other==type;
    }
    boolean grazes(){return this!=WOLF && this!=ZOMBIE;}
    boolean food(BlockState block){
        return switch(this){
            case COW -> block.is(Blocks.GRASS_BLOCK) || block.is(Blocks.SHORT_GRASS) || block.is(Blocks.TALL_GRASS);
            case VILLAGER -> block.is(Blocks.HAY_BLOCK)
                || (block.getBlock() instanceof CropBlock crop && crop.isMaxAge(block));
            case BAT -> block.is(BlockTags.LEAVES) || block.is(BlockTags.FLOWERS);
            case SLIME -> block.is(BlockTags.MOSS_BLOCKS);
            default -> false;
        };
    }
    boolean flies(){return this==BAT;}
    boolean opens(){return this==VILLAGER;}
    boolean mayWalk(){return this!=SLIME && !flies();}
    Mob spawn(ServerLevel level){
        if((this==SLIME || this==ZOMBIE) && level.getDifficulty()==Difficulty.PEACEFUL)
            throw new IllegalArgumentException("hostile species require non-peaceful difficulty");
        var bot=type.create(level,EntitySpawnReason.COMMAND);
        if(bot==null)throw new IllegalArgumentException("cannot create "+id());
        if(bot instanceof Bat bat){bat.setResting(false);bat.setNoGravity(true);}
        if(bot instanceof Slime slime)slime.setSize(1,true);
        bot.setSilent(true);bot.setPersistenceRequired();bot.addTag("jepa_nano");
        return bot;
    }
}
