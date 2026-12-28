package nano;

import java.util.Locale;
import net.minecraft.world.entity.*;
import net.minecraft.world.entity.ambient.Bat;
import net.minecraft.world.entity.monster.cubemob.Slime;
import net.minecraft.world.Difficulty;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.ItemTags;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.block.SweetBerryBushBlock;
import net.minecraft.world.level.block.CaveVines;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.CropBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.server.level.ServerLevel;

// Stable wire codes, independent of enum declaration order. Source 1 is a player.
enum Species {
    VILLAGER(EntityTypes.VILLAGER,0,15,32,5,5,.15f,2,2,Move.LAND,Diet.CROP,Family.VILLAGE),
    COW(EntityTypes.COW,2,9,4,1,10,.14f,3,2,Move.LAND,Diet.GRASS,Family.PAIR),
    WOLF(EntityTypes.WOLF,3,15,16,3,5,.20f,3,3,Move.LAND,Diet.HUNT,Family.PAIR),
    ZOMBIE(EntityTypes.ZOMBIE,4,9,8,2,10,.13f,1,1,Move.LAND,Diet.HUNT,Family.NONE),
    SLIME(EntityTypes.SLIME,5,5,2,1,20,.15f,1,2,Move.HOP,Diet.MOSS,Family.SPLIT),
    BAT(EntityTypes.BAT,6,9,6,2,5,.19f,2,3,Move.AIR,Diet.CANOPY,Family.NONE),
    SHEEP(EntityTypes.SHEEP,7,9,8,2,10,.15f,2,2,Move.LAND,Diet.GRASS,Family.PAIR),
    PIG(EntityTypes.PIG,8,9,8,2,10,.15f,2,2,Move.LAND,Diet.ROOT,Family.PAIR),
    CHICKEN(EntityTypes.CHICKEN,9,9,8,2,10,.15f,2,2,Move.LAND,Diet.SEED,Family.PAIR),
    RABBIT(EntityTypes.RABBIT,10,9,8,2,10,.15f,2,2,Move.HOP,Diet.GARDEN,Family.PAIR),
    FOX(EntityTypes.FOX,11,9,8,2,10,.15f,2,2,Move.LAND,Diet.BERRY,Family.PAIR),
    CAT(EntityTypes.CAT,12,9,8,2,10,.15f,2,2,Move.LAND,Diet.HUNT,Family.NATIVE),
    ZOMBIE_VILLAGER(EntityTypes.ZOMBIE_VILLAGER,13,9,8,2,10,.15f,2,2,Move.LAND,Diet.HUNT,Family.NONE),
    HUSK(EntityTypes.HUSK,14,9,8,2,10,.15f,2,2,Move.LAND,Diet.HUNT,Family.NONE),
    FROSTBITE(EntityTypes.FROSTBITE,15,9,8,2,10,.15f,2,2,Move.LAND,Diet.HUNT,Family.NONE),
    SPIDER(EntityTypes.SPIDER,16,9,8,2,10,.15f,2,2,Move.CLIMB,Diet.INSECT,Family.NONE),
    CAVE_SPIDER(EntityTypes.CAVE_SPIDER,17,9,8,2,10,.15f,2,2,Move.CLIMB,Diet.CAVE,Family.NONE),
    BEE(EntityTypes.BEE,18,9,8,2,10,.15f,2,2,Move.AIR,Diet.NECTAR,Family.HIVE),
    PARROT(EntityTypes.PARROT,19,9,8,2,10,.15f,2,2,Move.AIR,Diet.DROP,Family.NONE),
    FROG(EntityTypes.FROG,20,9,8,2,10,.15f,2,2,Move.AMPHIBIOUS,Diet.HUNT,Family.EGGS),
    TADPOLE(EntityTypes.TADPOLE,21,9,8,2,10,.15f,2,2,Move.WATER,Diet.PLANKTON,Family.CHANGE),
    TURTLE(EntityTypes.TURTLE,22,9,8,2,10,.15f,2,2,Move.AMPHIBIOUS,Diet.SEAGRASS,Family.EGGS),
    AXOLOTL(EntityTypes.AXOLOTL,23,9,8,2,10,.15f,2,2,Move.WATER,Diet.HUNT,Family.PAIR);

    enum Move { LAND, HOP, CLIMB, AIR, AMPHIBIOUS, WATER }
    enum Diet { CROP, GRASS, HUNT, MOSS, CANOPY, ROOT, SEED, GARDEN, BERRY, INSECT, CAVE, NECTAR, DROP, PLANKTON, SEAGRASS }
    enum Family { NONE, PAIR, VILLAGE, NATIVE, SPLIT, HIVE, EGGS, CHANGE }
    final Move move;
    final Diet diet;
    final Family family;
    private static final Species[] ALL=values();
    boolean extended(){return source>6;}
    boolean pairs(){return family==Family.PAIR || family==Family.HIVE || family==Family.EGGS;}
    boolean water(){return move==Move.AMPHIBIOUS || move==Move.WATER;}
    boolean feedingHabitat(Mob mob){
        if(move==Move.WATER)return mob.isInWater();
        if(mob.isInWater())return water();
        return mob.onGround() || flies() || move==Move.CLIMB && mob.onClimbable();
    }

    final EntityType<? extends Mob> type;
    final int source,rays,memory,depth,interval,metabolism,effort;
    final float speed;
    Species(EntityType<? extends Mob> type,int source,int rays,int memory,int depth,int interval,float speed,int metabolism,int effort,
            Move move,Diet diet,Family family) {
        this.move=move;this.diet=diet;this.family=family;
        this.type=type;this.source=source;this.rays=rays;this.memory=memory;
        this.depth=depth;this.interval=interval;this.speed=speed;
        this.metabolism=metabolism;this.effort=effort;
    }
    String id(){return name().toLowerCase(Locale.ROOT);}
    static Species of(Entity e){
        for(Species s:ALL)if(s.type==e.getType())return s;
        return null;
    }
    boolean fears(EntityType<?> other){
        return switch(this){
            case COW, SHEEP, FOX -> other==EntityTypes.WOLF;
            case RABBIT -> other==EntityTypes.WOLF || other==EntityTypes.FOX || other==EntityTypes.CAT;
            case CHICKEN, TURTLE -> other==EntityTypes.FOX;
            case SLIME -> Ecology.ENABLED && other==EntityTypes.FROG;
            case TADPOLE -> other==EntityTypes.AXOLOTL;
            case VILLAGER -> other==EntityTypes.ZOMBIE || Ecology.ENABLED && (other==EntityTypes.ZOMBIE_VILLAGER
                || other==EntityTypes.HUSK || other==EntityTypes.FROSTBITE);
            default -> false;
        };
    }
    boolean hunts(EntityType<?> other){
        return switch(this){
            case WOLF -> other==EntityTypes.COW || other==EntityTypes.SHEEP || Ecology.ENABLED && other==EntityTypes.RABBIT;
            case ZOMBIE, HUSK, FROSTBITE, ZOMBIE_VILLAGER -> other==EntityTypes.VILLAGER;
            case FOX -> other==EntityTypes.CHICKEN || other==EntityTypes.RABBIT;
            case CAT -> other==EntityTypes.RABBIT;
            case FROG -> other==EntityTypes.SLIME || other==EntityTypes.MAGMA_CUBE;
            case AXOLOTL -> other==EntityTypes.COD || other==EntityTypes.SALMON || other==EntityTypes.TROPICAL_FISH
                || other==EntityTypes.PUFFERFISH || other==EntityTypes.TADPOLE;
            default -> false;
        };
    }
    boolean follows(EntityType<?> other){return (this==COW || this==WOLF || this==SHEEP) && other==type;}
    boolean grazes(){return diet!=Diet.HUNT && diet!=Diet.DROP;}
    boolean eatsItems(){return diet==Diet.ROOT || diet==Diet.SEED || diet==Diet.DROP || diet==Diet.INSECT;}
    boolean eats(ItemStack stack){
        return switch(diet){
            case ROOT -> stack.is(ItemTags.PIG_FOOD);
            case SEED -> stack.is(ItemTags.CHICKEN_FOOD);
            case DROP -> stack.is(ItemTags.PARROT_FOOD);
            case INSECT -> stack.is(Items.ROTTEN_FLESH);
            default -> false;
        };
    }
    private static boolean grass(BlockState block){
        return block.is(Blocks.GRASS_BLOCK) || block.is(Blocks.SHORT_GRASS) || block.is(Blocks.TALL_GRASS);
    }
    boolean food(BlockState block){
        boolean ripe=block.getBlock() instanceof CropBlock crop && crop.isMaxAge(block);
        return switch(diet){
            case GRASS -> grass(block);
            case CROP -> block.is(Blocks.HAY_BLOCK) || ripe;
            case CANOPY -> block.is(BlockTags.LEAVES) || block.is(BlockTags.FLOWERS);
            case MOSS -> block.is(BlockTags.MOSS_BLOCKS);
            case GARDEN -> grass(block) || ripe && block.is(Blocks.CARROTS);
            case ROOT -> ripe && (block.is(Blocks.CARROTS) || block.is(Blocks.POTATOES) || block.is(Blocks.BEETROOTS));
            case SEED, INSECT -> block.is(Blocks.SHORT_GRASS) || block.is(Blocks.TALL_GRASS);
            case CAVE -> block.is(Blocks.COBWEB) || block.is(Blocks.GLOW_LICHEN);
            case BERRY -> block.is(Blocks.SWEET_BERRY_BUSH) && block.getValue(SweetBerryBushBlock.AGE)>=2
                || CaveVines.hasGlowBerries(block);
            case NECTAR -> block.is(BlockTags.FLOWERS);
            case PLANKTON -> block.is(Blocks.WATER) && block.getFluidState().isSource();
            case SEAGRASS -> block.is(Blocks.SEAGRASS) || block.is(Blocks.TALL_SEAGRASS);
            default -> false;
        };
    }
    boolean flies(){return move==Move.AIR;}
    boolean opens(){return this==VILLAGER;}
    boolean mayWalk(){return this!=SLIME && !flies() && move!=Move.WATER;}
    Mob spawn(ServerLevel level){
        if(extended() && !Ecology.ENABLED)throw new IllegalArgumentException("enable jepa.ecology for this species");
        if(type.getCategory()==MobCategory.MONSTER && level.getDifficulty()==Difficulty.PEACEFUL)
            throw new IllegalArgumentException("hostile species require non-peaceful difficulty");
        var bot=type.create(level,EntitySpawnReason.COMMAND);
        if(bot==null)throw new IllegalArgumentException("cannot create "+id());
        if(bot instanceof Bat bat){bat.setResting(false);bat.setNoGravity(true);}
        if(bot instanceof Slime slime)slime.setSize(1,true);
        bot.setSilent(true);bot.setPersistenceRequired();bot.addTag("jepa_nano");
        return bot;
    }
}
