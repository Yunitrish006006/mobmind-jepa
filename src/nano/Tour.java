package nano;

import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.minecraft.commands.Commands;

// Private guide only. Observation works independently of the guide and datapack.
final class Tour {
    static final boolean ENABLED=Ecology.ENABLED && Boolean.getBoolean("jepa.tour");
    static void request(Brain b){
        if(b.bot.entityTags().contains("mm_guest") && b.bot.removeTag("mm_meal"))
            b.overrideNeeds(Needs.percent(b.species==Species.VILLAGER?20:90,0));
    }
    static void init(){
        if(!ENABLED)return;
        CommandRegistrationCallback.EVENT.register((dispatcher,context,env)->dispatcher.register(
            Commands.literal("safari").executes(c->{
                var source=c.getSource();
                source.getPlayerOrException();
                source.getServer().getCommands().performPrefixedCommand(source,"trigger safari set 1");
                return 1;
            })));
    }
}
