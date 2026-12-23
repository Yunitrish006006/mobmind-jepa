package nano;

import java.io.*;
import java.nio.file.*;

// Check all eligible multi-step windows, including the two deployment readouts.
public final class RolloutParity {
    public static void main(String[] args) throws IOException {
        Model model=new Model(Path.of(args[0]));
        if(!model.scored)throw new AssertionError("NAN2 required");
        Model.State state=new Model.State();
        float[] x=new float[128], a=new float[16];
        try(var in=new DataInputStream(new BufferedInputStream(Files.newInputStream(Path.of(args[1]))))){
            for(int steps:new int[]{1,3,5}){
                if(in.readInt()!=steps)throw new IOException("unexpected horizon");
                int n=in.readInt();
                if(n<=0)throw new IOException("no windows");
                double worst=0;
                for(int row=0;row<n;row++){
                    for(int i=0;i<x.length;i++)x[i]=in.readFloat();
                    model.encode(state,x);
                    for(int t=0;t<steps;t++){
                        for(int i=0;i<a.length;i++)a[i]=in.readFloat();
                        model.step(state,t==0?state.encoded:state.prediction,a);
                    }
                    for(float v:state.prediction)worst=Math.max(worst,Math.abs(v-in.readFloat()));
                    worst=Math.max(worst,Math.abs(model.risk(state.prediction)-in.readFloat()));
                    worst=Math.max(worst,Math.abs(model.space(state.prediction)-in.readFloat()));
                }
                if(!(worst<=1e-4))throw new AssertionError("parity "+worst);
                System.out.printf(java.util.Locale.ROOT,"steps=%d rows=%d max_abs=%.9g%n",steps,n,worst);
            }
            if(in.read()!=-1)throw new IOException("trailing parity data");
        }
    }
}
