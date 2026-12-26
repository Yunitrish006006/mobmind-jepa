package late;

import java.util.HashMap;
import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.minecraft.commands.Commands;
import net.minecraft.server.permissions.PermissionCheck;
import net.minecraft.server.permissions.Permissions;
import net.minecraft.world.entity.EntityTypes;

// Only the disposable --late-cows jar contains this command. Read two frozen
// snapshots outside JFR without installing a tick hook or changing any entity.
public final class LateProbe implements DedicatedServerModInitializer {
    public void onInitializeServer(){
        CommandRegistrationCallback.EVENT.register((dispatcher,ctx,env)->dispatcher.register(
            Commands.literal("measure_late_cows")
                .requires(Commands.hasPermission(new PermissionCheck.Require(Permissions.COMMANDS_ADMIN)))
                .executes(c->{
                    int total=0,offGround=0,horizontal=0,wall=0,maxCell=0,pairs=0;
                    var cells=new HashMap<Long,Integer>();
                    for(var e:c.getSource().getLevel().getAllEntities()){
                        if(e.getType()!=EntityTypes.COW || !e.isAlive())continue;
                        total++;
                        if(!e.onGround())offGround++;
                        if(e.horizontalCollision){
                            horizontal++;
                            // Glass at block coordinates -51 and 51. Count
                            // contact with its inside face, not causal events.
                            var box=e.getBoundingBox();
                            if(box.minX<=-50+1e-6 || box.minZ<=-50+1e-6 ||
                               box.maxX>=51-1e-6 || box.maxZ>=51-1e-6)wall++;
                        }
                        long cell=((long)(e.getBlockX()>>2)<<32) | ((e.getBlockZ()>>2)&0xffff_ffffL);
                        int size=cells.merge(cell,1,Integer::sum);
                        pairs+=size-1;
                        maxCell=Math.max(maxCell,size);
                    }
                    System.out.println("LATE_COWS count="+total+" off_ground="+offGround+
                        " horizontal_collision="+horizontal+" horizontal_at_wall="+wall+
                        " max_cows_in_4x4="+maxCell+" pairs_in_same_4x4="+pairs);
                    return total;
                })));
    }
}
