package nano;

import java.io.*;
import java.nio.file.*;

public class Parity {
    public static void main(String[] args) throws IOException {
        Path path=Path.of(args[0]);
        Model model=new Model(path);
        var state=new Model.State();
        float[] x=new float[128],a=new float[16];
        double worst=0;
        int rows=0;
        try(var in=new DataInputStream(new BufferedInputStream(Files.newInputStream(Path.of(args[1]))))){
            while(in.available()>0) {
                for(int i=0;i<x.length;i++)x[i]=in.readFloat();
                for(int i=0;i<a.length;i++)a[i]=in.readFloat();
                model.predict(state,x,a);
                for(float value:state.prediction)worst=Math.max(worst,Math.abs(value-in.readFloat()));
                if(model.scored) {
                    worst=Math.max(worst,Math.abs(model.risk(state.prediction)-in.readFloat()));
                    worst=Math.max(worst,Math.abs(model.space(state.prediction)-in.readFloat()));
                }
                rows++;
            }
        }
        if(rows==0 || !(worst<=1e-4))throw new AssertionError("parity "+worst);
        byte[] bad=Files.readAllBytes(path);
        bad[26]^=1;
        var tmp=Files.createTempFile(Path.of("build"),"corruption",".bin");
        try {
            Files.write(tmp,bad);
            try {new Model(tmp);throw new AssertionError("accepted corrupt model");}
            catch(IOException expected){}
        } finally {Files.delete(tmp);}
        System.out.printf("id=%d, rows=%d, max_abs=%.9g, CRC rejection OK%n",model.version,rows,worst);
    }
}
