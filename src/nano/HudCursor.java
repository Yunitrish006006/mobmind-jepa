package nano;

import java.util.Set;
import java.util.function.Consumer;
import nano.mixin.DisplayAccess;
import nano.mixin.TextDisplayAccess;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.network.protocol.Packet;
import net.minecraft.network.protocol.game.ClientboundAddEntityPacket;
import net.minecraft.network.protocol.game.ClientboundRemoveEntitiesPacket;
import net.minecraft.network.protocol.game.ClientboundSetEntityDataPacket;
import net.minecraft.network.protocol.game.ClientboundTeleportEntityPacket;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.util.Brightness;
import net.minecraft.world.entity.Display;
import net.minecraft.world.entity.Display.TextDisplay;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.PositionMoveRotation;
import net.minecraft.world.phys.Vec3;

// One cursor per viewer. Vanilla allocates the ID and packs the metadata,
// but the display is never added to the level or tracked by other players.
final class HudCursor {
    private final Consumer<Packet<?>> sink;
    private TextDisplay marker;
    private boolean locked;

    HudCursor(){this(null);}
    HudCursor(Consumer<Packet<?>> sink){this.sink=sink;}

    int id(){return marker==null?-1:marker.getId();}

    private void send(ServerPlayer viewer,Packet<?> packet){
        if(sink!=null)sink.accept(packet);
        else viewer.connection.send(packet);
    }

    void show(ServerPlayer viewer,Mob subject,boolean locked){
        if(marker!=null && marker.level()!=viewer.level())hide(viewer);
        double x=subject.getX(),y=subject.getBoundingBox().maxY+(subject.hasCustomName()?.55:.2),z=subject.getZ();
        boolean spawn=marker==null;
        if(spawn){
            marker=new TextDisplay(EntityTypes.TEXT_DISPLAY,viewer.level());
            marker.setPos(x,y,z);
            var display=(DisplayAccess)marker;
            display.jepaBillboard(Display.BillboardConstraints.CENTER);
            display.jepaBrightness(Brightness.FULL_BRIGHT);
            var text=(TextDisplayAccess)marker;
            text.jepaBackground(0);
            text.jepaFlags(TextDisplay.FLAG_SHADOW);
            send(viewer,new ClientboundAddEntityPacket(id(),marker.getUUID(),x,y,z,0,0,
                    EntityTypes.TEXT_DISPLAY,0,Vec3.ZERO,0));
        }else if(marker.distanceToSqr(x,y,z)>1e-6){
            marker.setPos(x,y,z);
            send(viewer,ClientboundTeleportEntityPacket.teleport(id(),PositionMoveRotation.of(marker),Set.of(),false));
        }
        if(spawn || this.locked!=locked){
            this.locked=locked;
            ((TextDisplayAccess)marker).jepaText(Component.literal("▼").withStyle(locked?ChatFormatting.GOLD:ChatFormatting.AQUA));
            send(viewer,new ClientboundSetEntityDataPacket(id(),marker.getEntityData().packDirty()));
        }
    }

    void hide(ServerPlayer viewer){
        if(marker==null)return;
        send(viewer,new ClientboundRemoveEntitiesPacket(id()));
        marker=null;
    }
}
