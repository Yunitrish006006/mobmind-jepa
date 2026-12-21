package labproxy;

import java.net.*;
import net.minecraft.server.Main;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyArg;

// Dedicated Main explicitly supplies NO_PROXY to Mojang's discovery service.
// Only this workspace needs to route that connection via its managed HTTP proxy.
@Mixin(Main.class)
abstract class DiscoveryProxy {
    @ModifyArg(method="main",index=0,at=@At(value="INVOKE",
        target="Lcom/mojang/authlib/services/MinecraftServicesDiscoveryService;create(Ljava/net/Proxy;Ljava/lang/String;)Lcom/mojang/authlib/services/MinecraftServicesDiscoveryService;"))
    private static Proxy useWorkspaceProxy(Proxy original) {
        String env=System.getenv("HTTPS_PROXY");
        if(env==null || env.isBlank())return original;
        var uri=URI.create(env);
        if(!"http".equalsIgnoreCase(uri.getScheme()) || uri.getHost()==null)return original;
        return new Proxy(Proxy.Type.HTTP,new InetSocketAddress(uri.getHost(),uri.getPort()>0?uri.getPort():80));
    }
}
