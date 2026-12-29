package nano;

import com.mojang.authlib.GameProfile;
import com.mojang.brigadier.CommandDispatcher;
import com.mojang.brigadier.exceptions.CommandSyntaxException;
import java.util.ArrayList;
import java.util.UUID;
import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.fabricmc.fabric.api.entity.FakePlayer;
import net.minecraft.ChatFormatting;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.TextColor;
import net.minecraft.network.protocol.Packet;
import net.minecraft.network.protocol.game.ClientboundAddEntityPacket;
import net.minecraft.network.protocol.game.ClientboundRemoveEntitiesPacket;
import net.minecraft.network.protocol.game.ClientboundSetEntityDataPacket;
import net.minecraft.network.protocol.game.ClientboundTeleportEntityPacket;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.permissions.PermissionSet;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.level.block.Blocks;
import static net.minecraft.commands.Commands.literal;

// Loaded only in the disposable stage. Keep selection, movement and packet
// assertions on the server thread, with no intervening simulation ticks.
public final class HudProbe implements DedicatedServerModInitializer {
    public void onInitializeServer(){
        CommandRegistrationCallback.EVENT.register((d,ctx,env)->d.register(
            literal("hudprobe").executes(c->{
                var src=c.getSource();
                try{
                    run(d,src);
                    src.sendSuccess(()->Component.literal("[JEPA] hudprobe=pass"),false);
                    return 1;
                }catch(CommandSyntaxException | RuntimeException e){
                    src.sendFailure(Component.literal("[JEPA] hudprobe=fail "+e));
                    return 0;
                }
            })));
    }

    private static void check(boolean ok,String message){
        if(!ok)throw new IllegalStateException(message);
    }

    private static Mob cow(ServerLevel level,double x,double z){
        var mob=EntityTypes.COW.create(level,EntitySpawnReason.COMMAND);
        mob.snapTo(x,190,z);
        check(level.addFreshEntity(mob) && Nano.managed(mob),"managed cow");
        return mob;
    }

    private static void wall(ServerLevel level,boolean solid){
        for(int y=190;y<=192;y++)for(int z=-1;z<=1;z++)
            level.setBlockAndUpdate(new BlockPos(3,y,z),(solid?Blocks.STONE:Blocks.AIR).defaultBlockState());
    }

    private static void command(CommandDispatcher<CommandSourceStack> d,ServerPlayer p,String action)
            throws CommandSyntaxException{
        var visitor=p.createCommandSourceStack().withPermission(PermissionSet.NO_PERMISSIONS);
        check(d.execute("jepa "+action,visitor)>0,action);
    }

    private static void run(CommandDispatcher<CommandSourceStack> d,CommandSourceStack src)
            throws CommandSyntaxException{
        var level=src.getLevel();
        check(level.tickRateManager().isFrozen() && !Tour.ENABLED,"requires frozen standalone server");
        var p=FakePlayer.get(level);
        var other=FakePlayer.get(level,new GameProfile(UUID.randomUUID(),"HudGuest"));
        p.snapTo(.5,189.5,.5,-90,0);
        other.snapTo(.5,189.5,.5,-90,0);
        // The near cow's flank intersects the ray. The far cow is dead center.
        var far=cow(level,10.5,.5);
        var near=cow(level,5.5,.85);
        try{
            check(!p.entityTags().contains("mm_hud"),"unexpected opt-in");
            command(d,p,"hud on");
            check(p.entityTags().contains("mm_hud") && Hud.aim(p)==near && Hud.target(p)==near,"foreground");
            var brain=Nano.instance.brain(near);
            String basic=HudText.overlay(brain,HudOptions.read().fields()).getString();
            check(basic.contains("飢餓") && basic.contains("疲勞") && basic.contains("營養") && basic.contains("血量")
                && !basic.contains("世") && !basic.contains("["),"basic privacy");
            var privateFields=HudOptions.parse("all","health").fields();
            String filtered=HudText.overlay(brain,privateFields).getString();
            check(filtered.contains("血量") && !filtered.contains("飢餓") && !filtered.contains("閒置")
                && !filtered.contains("營養") && !filtered.contains("疲勞"),"field filtering");
            check(HudText.overlay(brain,HudOptions.parse("all","").fields()).getString()
                .equals(near.getName().getString()),"name only");
            check(!HudOptions.parse("admin","all").allows(false) && HudOptions.parse("admin","all").allows(true)
                && !HudOptions.parse("off","all").allows(true),"access policy");
            p.setYRot(-102);
            check(Hud.aim(p)==null,"nearby cow outside ray");
            p.setYRot(-90);
            String details="jepa hud details";
            check(!d.parse(details,src.withEntity(p)).getReader().canRead(),"admin details missing");
            check(d.execute(details,src.withEntity(p))>0,"admin details");
            try{
                check(d.execute(details,p.createCommandSourceStack().withPermission(PermissionSet.NO_PERMISSIONS))==0,
                    "visitor executed details");
            }catch(CommandSyntaxException denied){
                // A permission-gated command node is hidden from this player.
            }
            command(d,p,"lock");
            check(Hud.locked(p) && Hud.target(p)==near,"initial lock");
            wall(level,true);
            check(Hud.aim(p)==null && Hud.target(p)==null,"visible through wall");
            check(Hud.locked(p) && d.execute(details,src.withEntity(p))==0,"occluded details or lost lock");
            wall(level,false);
            check(Hud.target(p)==near && Hud.locked(p),"reacquired after wall");
            command(d,p,"hud off");
            check(!p.entityTags().contains("mm_hud") && !Hud.locked(p),"off");
            command(d,p,"lock");
            check(p.entityTags().contains("mm_hud") && Hud.locked(p),"lock auto-on");
            far.snapTo(.5,190,6.5);
            p.setYRot(0);
            check(Hud.aim(p)==far && Hud.target(p)==near,"turned away");
            check(!Hud.locked(other) && !other.entityTags().contains("mm_hud"),"shared state");
            command(d,other,"lock");
            command(d,p,"unlock");
            check(!Hud.locked(p) && Hud.target(p)==far && Hud.locked(other),"unlock isolation");
            Hud.clear(other);
            check(!Hud.locked(other),"lifecycle cleanup");

            p.setYRot(-90);
            command(d,p,"lock");
            near.snapTo(22.5,190,.5);
            check(Hud.aim(p)==null && Hud.target(p)==near && Hud.locked(p),"extended lock range");
            near.snapTo(35.5,190,.5);
            check(Hud.target(p)==null && !Hud.locked(p),"out of range");
            near.snapTo(5.5,190,.5);
            command(d,p,"lock");
            near.kill(level);
            check(Hud.target(p)==null && !Hud.locked(p),"dead subject");
            p.setYRot(0);
            command(d,p,"lock");
            check(Hud.locked(p) && Hud.target(p)==far,"relock");
            command(d,p,"hud off");
            check(!p.entityTags().contains("mm_hud") && !Hud.locked(p),"off while locked");
            packets(p,other,far);
        }finally{
            Hud.clear(p);
            Hud.clear(other);
            near.discard();
            far.discard();
            wall(level,false);
        }
    }

    private static boolean arrow(Packet<?> packet,int id,ChatFormatting color){
        return packet instanceof ClientboundSetEntityDataPacket data && data.id()==id
            && data.packedItems().stream().anyMatch(v->v.value() instanceof Component text
                && text.getString().equals("▼") && TextColor.fromLegacyFormat(color).equals(text.getStyle().getColor()));
    }

    private static void packets(ServerPlayer p,ServerPlayer other,Mob cow){
        var sent=new ArrayList<Packet<?>>();
        var separate=new ArrayList<Packet<?>>();
        var cursor=new HudCursor(sent::add);
        var second=new HudCursor(separate::add);
        cursor.show(p,cow,false);
        int id=cursor.id();
        check(sent.size()==2 && sent.getFirst() instanceof ClientboundAddEntityPacket add
            && add.getId()==id && add.getType()==EntityTypes.TEXT_DISPLAY
            && add.getX()==cow.getX() && add.getZ()==cow.getZ() && add.getY()>cow.getBoundingBox().maxY
            && arrow(sent.getLast(),id,ChatFormatting.AQUA),"spawn and metadata");
        check(p.level().getEntity(id)==null && separate.isEmpty(),"cursor leaked");
        sent.clear();
        second.show(other,cow,false);
        check(second.id()!=id && separate.size()==2 && p.level().getEntity(second.id())==null,"viewer id");
        cursor.show(p,cow,false);
        check(sent.isEmpty(),"redundant idle packets");
        cursor.show(p,cow,true);
        check(sent.size()==1 && arrow(sent.removeFirst(),id,ChatFormatting.GOLD),"lock metadata");
        cow.setPos(cow.position().add(0,0,1));
        cursor.show(p,cow,true);
        check(sent.size()==1 && sent.removeFirst() instanceof ClientboundTeleportEntityPacket move
            && move.id()==id && move.change().position().z()==cow.getZ(),"cursor movement");
        cursor.hide(p);
        cursor.hide(p);
        check(sent.size()==1 && sent.getFirst() instanceof ClientboundRemoveEntitiesPacket remove
            && remove.entityIds().size()==1 && remove.entityIds().getInt(0)==id,"remove once");
        check(separate.size()==2 && second.id()!=-1,"viewer packets mixed");
        second.hide(other);
    }
}
