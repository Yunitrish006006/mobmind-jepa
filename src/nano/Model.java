package nano;

import java.io.*;
import java.nio.file.*;
import java.util.zip.CRC32;

public final class Model {
    // Sixteen-byte header: magic/version, training id, payload CRC32.
    final long version;
    private final float[] weights;
    final boolean scored;
    Model(Path file) throws IOException {
        long size=Files.size(file);
        if(size!=62224 && size!=62488)throw new IOException("wrong model size");
        scored=size==62488;
        weights=new float[scored?15618:15552];
        byte[] bytes=Files.readAllBytes(file);
        var in=new DataInputStream(new ByteArrayInputStream(bytes));
        if(in.readInt()!=(scored?0x4e414e32:0x4e414e31)) throw new IOException("bad model version");
        version=in.readLong();
        var crc=new CRC32();
        crc.update(bytes,16,bytes.length-16);
        if((int)crc.getValue()!=in.readInt()) throw new IOException("checksum mismatch");
        for(int i=0;i<weights.length;i++) {
            weights[i]=in.readFloat();
            if(!Float.isFinite(weights[i]) || Math.abs(weights[i])>100) throw new IOException("invalid weight");
        }
    }
    static final class State {
        final float[] encoded=new float[32];
        final float[] hidden=new float[64], context=new float[48], prediction=new float[32];
        final float[] choicePrefix=new float[64];
    }
    private int dense(int offset,float[] x,float[] y,int rows,boolean relu) {
        int bias=offset+rows*x.length;
        for(int i=0;i<rows;i++) {
            float v=weights[bias+i];
            for(int j=0;j<x.length;j++) v+=weights[offset++]*x[j];
            y[i]=relu?Math.max(v,0f):v;
        }
        return bias+rows;
    }
    void encode(State state,float[] x) {
        int k=dense(0,x,state.hidden,64,true);
        dense(k,state.hidden,state.encoded,32,false);
    }
    void step(State state,float[] latent,float[] a) {
        System.arraycopy(latent,0,state.context,0,32);
        System.arraycopy(a,0,state.context,32,16);
        int k=dense(10336,state.context,state.hidden,64,true);
        dense(k,state.hidden,state.prediction,32,false);
    }
    // First-step candidates share the encoded observation. Keep the partial sums
    // before ReLU so the action terms retain dense()'s FP32 addition order.
    private static final int PREDICTOR=10336, STRIDE=32+16, BIAS=PREDICTOR+64*STRIDE;
    void prepareChoices(State state) {
        for(int i=0,row=PREDICTOR;i<64;i++,row+=STRIDE){
            float v=weights[BIAS+i];
            for(int j=0;j<32;j++)v+=weights[row+j]*state.encoded[j];
            state.choicePrefix[i]=v;
        }
    }
    void stepChoice(State state,float[] action) {
        for(int i=0,row=PREDICTOR+32;i<64;i++,row+=STRIDE){
            float v=state.choicePrefix[i];
            for(int j=0;j<16;j++)v+=weights[row+j]*action[j];
            state.hidden[i]=Math.max(v,0f);
        }
        dense(BIAS+64,state.hidden,state.prediction,32,false);
    }
    public void predict(State state,float[] x,float[] a) {
        encode(state,x);
        step(state,state.encoded,a);
    }
    private float linear(float[] z,int offset) {
        float v=weights[offset+32];
        for(int i=0;i<32;i++)v+=z[i]*weights[offset+i];
        return v;
    }
    float risk(float[] z){return (float)(1/(1+Math.exp(-linear(z,15552))));}
    float space(float[] z){return Math.clamp(linear(z,15585),0f,1f);}
}
