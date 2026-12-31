package nano;

import dev.totem.core.api.v1.settings.EntitySettingsProvider;
import java.util.*;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.permissions.Permissions;
import net.minecraft.world.entity.EntityType;

/** Lazy server-only integration. Nothing in the standalone initializer references Core. */
public final class JepaSettingsPage implements EntitySettingsProvider {
    @Override public String id(){return "jepa";}

    private static String key(Species type){return EntityType.getKey(type.type).toString();}
    private static Group group(Species type){
        return switch(type){
            case VILLAGER,BAT -> Group.OTHER;
            case ZOMBIE,SLIME,ZOMBIE_VILLAGER,HUSK,FROSTBITE,SPIDER,CAVE_SPIDER,DROWNED,
                    HOGLIN,PIGLIN,MAGMA_CUBE -> Group.MONSTERS;
            case FROG,TADPOLE,TURTLE,AXOLOTL,COD,SALMON,TROPICAL_FISH,PUFFERFISH,SQUID,
                    GLOW_SQUID,DOLPHIN,NAUTILUS -> Group.AQUATIC;
            default -> Group.ANIMALS;
        };
    }

    @Override public Page read(ServerPlayer player){
        Nano owner=Nano.instance;
        return snapshot(owner.settings(),owner.managedCounts());
    }

    static Page snapshot(Settings current,int[] counts){
        var defaults=Settings.defaults();
        List<Row> rows=new ArrayList<>();
        for(Species type:Species.values()){
            Lock lock=type.extended() && !Ecology.ENABLED ? Lock.ECOLOGY_DISABLED : Lock.OPEN;
            rows.add(new Row(key(type),group(type),lock,current.species().contains(type),
                    defaults.contains(type),counts[type.ordinal()]));
        }
        return new Page("jepa",switch(current.mode()){
            case FULL -> Mode.ALL;
            case HYBRID -> Mode.CUSTOM;
            case TEST -> Mode.NONE;
        },rows);
    }

    @Override public boolean apply(ServerPlayer player,Mode mode,Set<String> selected){
        if(!player.permissions().hasPermission(Permissions.COMMANDS_ADMIN))return false;
        Nano owner=Nano.instance;
        Settings current=owner.settings();
        var types=EnumSet.noneOf(Species.class);
        for(Species type:Species.values()){
            boolean enabled=selected.contains(key(type));
            if(type.extended() && !Ecology.ENABLED && enabled!=current.species().contains(type))return false;
            if(enabled)types.add(type);
        }
        if(types.size()!=selected.size())return false;
        Settings next=current.selection(switch(mode){
            case ALL -> Settings.Mode.FULL;
            case CUSTOM -> Settings.Mode.HYBRID;
            case NONE -> Settings.Mode.TEST;
        },types);
        return owner.applySettings(player.createCommandSourceStack(),next);
    }
}
