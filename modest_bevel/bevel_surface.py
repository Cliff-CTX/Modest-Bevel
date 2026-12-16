# SPDX-License-Identifier: GPL-3.0-or-later
"""Solid preview shading using Workbench's public light data and lighting model.

Reference: Blender 5.2.3 workbench_matcap_lib.glsl, workbench_world_light_lib.glsl
and workbench_resources.cc (GPL-2.0-or-later, Blender Authors).
This draws tool surfaces only; screen-space cavity and shadows remain owned by
the viewport. Output stays scene-linear: Blender's framebuffer handles display
conversion, just as it does for the other POST_VIEW overlays.
"""
from array import array
from math import sqrt

import gpu
from mathutils import Matrix, Vector


DEPTH_OFFSET_GLSL = '''
    float preview_depth_offset(vec4 clip, float separation, vec4 depthParameters) {
        // Separation is a tiny model-relative distance in view space, not NDC.
        // Project it into depth so zooming out cannot expose a rear wall.
        float distance = separation * depthParameters.z;
        float delta;
        if (depthParameters.w > .5) {
            float z = max(clip.w,1e-6);
            delta = depthParameters.y * distance / (z * max(z-distance,1e-6));
        }
        else {
            delta = depthParameters.x * distance;
        }
        return delta * clip.w;
    }
'''


def make_preview_shader():
    interface = gpu.types.GPUStageInterfaceInfo('modestbevel_bevel_surface')
    interface.smooth('VEC3', 'viewNormal')
    interface.smooth('VEC3', 'viewPosition')
    interface.flat('VEC3', 'materialColor')
    interface.flat('VEC2', 'materialProperties')
    info = gpu.types.GPUShaderCreateInfo()
    info.push_constant('MAT4', 'projectionView')
    info.push_constant('VEC4', 'surfaceStyle')
    info.typedef_source('''
        struct PreviewLighting {
            mat4 viewMatrix;
            vec4 options;
            vec4 ambient;
            vec4 colorOverride;
            vec4 depthParameters;
            vec4 direction[4];
            vec4 diffuse[4];
            vec4 specular[4];
        };
    ''')
    info.uniform_buf(0, 'PreviewLighting', 'lighting')
    info.sampler(0, 'FLOAT_2D', 'matcapDiffuse')
    info.sampler(1, 'FLOAT_2D', 'matcapSpecular')
    info.vertex_in(0, 'VEC3', 'pos')
    info.vertex_in(1, 'VEC3', 'normal')
    info.vertex_in(2, 'VEC3', 'baseColor')
    info.vertex_in(3, 'VEC2', 'materialData')
    info.vertex_out(interface)
    info.fragment_out(0, 'VEC4', 'outColor')
    info.vertex_source(DEPTH_OFFSET_GLSL + '''
        void main() {
            gl_Position = projectionView * vec4(pos, 1.0);
            gl_Position.z -= preview_depth_offset(gl_Position,fract(surfaceStyle.a),lighting.depthParameters);
            viewNormal = mat3(lighting.viewMatrix) * normal;
            viewPosition = (lighting.viewMatrix * vec4(pos, 1.0)).xyz;
            materialColor = baseColor;
            materialProperties = materialData;
        }
    ''')
    info.fragment_source('''
        vec2 matcap_uv(vec3 I, vec3 N) {
            float a = 1.0 / max(1.0 + I.z, 1e-8);
            float b = -I.x * I.y * a;
            vec3 b1 = vec3(1.0 - I.x * I.x * a, b, -I.x);
            vec3 b2 = vec3(b, 1.0 - I.y * I.y * a, -I.y);
            return vec2(dot(b1,N),dot(b2,N)) * .496 + .5;
        }
        float wrapped(float NL, float wrap) {
            return clamp((NL + wrap) / ((1.0 + wrap)*(1.0 + wrap)), 0.0, 1.0);
        }
        vec3 studio_color(vec3 base, float roughness, float metallic, vec3 N, vec3 I) {
            bool specular = lighting.ambient.a > .5;
            vec3 diffuseColor = specular ? base*(1.0-metallic) : base;
            vec3 specularColor = specular ? mix(vec3(.05),base,metallic) : vec3(0.0);
            if (specular) {
                float fresnel = exp2(-8.35 * clamp(dot(N,I),0.0,1.0)) * (1.0-roughness);
                specularColor = mix(specularColor,vec3(1.0),fresnel);
            }
            vec3 diffuseLight = lighting.ambient.rgb;
            vec3 specularLight = lighting.ambient.rgb;
            vec3 R = -reflect(I,N);
            for (int i=0; i<4; i++) {
                vec3 L = lighting.direction[i].xyz;
                float wrap = lighting.diffuse[i].a;
                float NL = dot(L,N);
                diffuseLight += wrapped(NL,wrap)*lighting.diffuse[i].rgb;
                if (specular) {
                    float angle = clamp(dot(normalize(L+I),N),0.0,1.0);
                    float shininess = exp2(10.0*(1.0-roughness)*(1.0-wrap)+1.0);
                    float light = pow(angle,shininess)*max(NL,0.0)*(shininess*.125+1.0);
                    float env = wrapped(dot(L,R),mix(wrap,1.0,roughness));
                    specularLight += mix(light,env,wrap*wrap)*lighting.specular[i].rgb;
                }
            }
            float energy = dot(specularColor,vec3(1.0/3.0));
            return diffuseLight*diffuseColor*(1.0-energy)+specularLight*specularColor;
        }
        void main() {
            vec3 N = normalize(viewNormal);
            vec3 I = lighting.options.y > .5 ? normalize(-viewPosition) : vec3(0,0,1);
            bool overrideColor = lighting.colorOverride.a > .5;
            vec3 base = overrideColor ? lighting.colorOverride.rgb : materialColor;
            vec3 rgb;
            if (lighting.options.x > 1.5) {
                rgb = base;
            }
            else if (lighting.options.x > .5) {
                vec2 uv = matcap_uv(I,N);
                rgb = texture(matcapDiffuse,uv).rgb*base;
                rgb += texture(matcapSpecular,uv).rgb*lighting.ambient.a;
            }
            else {
                // Workbench lights both sides for Studio; MatCap retains the original normal.
                if (!gl_FrontFacing) N = -N;
                float roughness = overrideColor ? lighting.options.z : materialProperties.x;
                float metallic = overrideColor ? 0.0 : materialProperties.y;
                rgb = studio_color(base,roughness,metallic,N,I);
            }
            outColor = vec4(max(rgb,vec3(0.0))*surfaceStyle.rgb,1.0);
        }
    ''')
    return gpu.shader.create_from_info(info)


def matcap_texture(path):
    """Keep diffuse/specular separate, as in Workbench. Decode once per MatCap."""
    import OpenImageIO as oiio
    import numpy as np
    image = oiio.ImageInput.open(path)
    if not image:
        raise ValueError('Cannot read MatCap')
    try:
        spec = image.spec()
        channels = list(spec.channelnames)
        pixels = image.read_image(format=oiio.FLOAT)
        diffuse = ['diffuse.'+c for c in 'RGB']
        names = diffuse if all(c in channels for c in diffuse) else list('RGB')
        textures = []
        for names in (names, ['specular.'+c for c in 'RGB']):
            rgba = np.zeros((spec.height,spec.width,4),dtype=np.float32)
            rgba[:,:,3] = 1
            if all(c in channels for c in names):
                rgba[:,:,:3] = pixels[::-1,:,[channels.index(c) for c in names]]
            data = gpu.types.Buffer('FLOAT',rgba.size,rgba.ravel())
            texture = gpu.types.GPUTexture((spec.width,spec.height),format='RGBA16F',data=data)
            texture.filter_mode(True)
            textures.append(texture)
        return tuple(textures)
    finally:
        image.close()


class SurfaceLighting:
    """One small uniform buffer per tool; never copy mesh data while orbiting."""
    def __init__(self):
        self.buffer = None
        self.values = None
        self.matcap_key = self.matcap = None
        self.depth_parameters = (1,0,1,0)
        self.black = gpu.types.GPUTexture((1,1),format='RGBA16F',
                                        data=gpu.types.Buffer('FLOAT',4,(0,0,0,1)))

    def upload(self, shader, view, mode, perspective, ambient=(0,0,0),
               specular=False, color=(.8,.8,.8), override=True, lights=(), projection=None, scale=1.):
        # GLSL matrices are column-major; all following fields are std140 vec4s.
        values = [v for column in view.transposed() for v in column]
        values += [mode,float(perspective),round(sqrt(.4)*255)/255,0]
        values += [*ambient,float(specular),*color,float(override)]
        projection = projection if projection is not None else Matrix.Identity(4)
        self.depth_parameters = (abs(projection[2][2]),abs(projection[2][3]),scale,float(perspective))
        values += self.depth_parameters
        for field in range(3):
            for i in range(4):
                values += list(lights[i][field]) if i < len(lights) else [0,0,0,0]
        if values != self.values:
            data = gpu.types.Buffer('FLOAT',len(values),array('f',values))
            if self.buffer is None:
                self.buffer = gpu.types.GPUUniformBuf(data)
            else:
                self.buffer.update(data)
            self.values = values
        shader.uniform_block('lighting',self.buffer)
        diffuse,specular = self.matcap or (self.black,self.black)
        shader.uniform_sampler('matcapDiffuse',diffuse)
        shader.uniform_sampler('matcapSpecular',specular)

    def bind(self, shader, context, prefs, obj):
        sh = context.space_data.shading
        view = context.region_data.view_matrix
        key = sh.studio_light if (sh.type=='SOLID' and sh.light=='MATCAP'
                                 and prefs.polygon_bevel_use_matcap) else None
        if self.matcap_key != key:
            self.matcap_key,self.matcap = key,None
            light = next((s for s in context.preferences.studio_lights
                          if s.type=='MATCAP' and s.name==key),None)
            if light:
                try:
                    self.matcap = matcap_texture(light.path)
                except (ImportError,RuntimeError,ValueError,TypeError) as exc:
                    print('Modest: MatCap unavailable:',exc)
        mode = 1 if self.matcap else 2 if sh.light=='FLAT' else 0
        light = (sh.selected_studio_light if sh.light=='STUDIO' else
                 next((s for s in context.preferences.studio_lights
                       if s.type=='STUDIO' and s.name=='Default'),None))
        ambient = tuple(light.light_ambient) if light else (.25,.25,.25)
        lights = []
        if light:
            rotation = Matrix.Identity(3)
            if sh.use_world_space_lighting:
                # Workbench maps the preset's Y-up frame into the world Z-up frame.
                rotation = view.to_3x3() @ Matrix.Rotation(-sh.studiolight_rotate_z,3,'Z')
                rotation = rotation @ Matrix(((1,0,0),(0,0,-1),(0,1,0)))
            for l in light.solid_lights:
                direction = rotation @ Vector(l.direction) if l.use else Vector((1,0,0))
                lights.append(((*direction,0),(*l.diffuse_color,l.smooth) if l.use else (0,0,0,0),
                               (*l.specular_color,0) if l.use else (0,0,0,0)))
        color = tuple(sh.single_color) if sh.color_type=='SINGLE' else tuple(obj.color[:3])
        override = sh.color_type in {'SINGLE','OBJECT'}
        specular = sh.show_specular_highlight and (bool(self.matcap) or (light and light.has_specular_highlight_pass))
        shader.bind()
        shader.uniform_float('projectionView',context.region_data.perspective_matrix)
        self.upload(shader,view,mode,context.region_data.is_perspective,ambient,
                    bool(specular),color,override,lights,context.region_data.window_matrix,
                    max(obj.dimensions.length,1e-12))
        style = (*[c*prefs.polygon_bevel_surface_brightness for c in prefs.polygon_bevel_surface_tint],0.)
        shader.uniform_float('surfaceStyle',style)
        return style


def face_material(obj, face):
    materials = getattr(getattr(obj,'data',None),'materials',())
    mat = materials[face.material_index] if face.material_index < len(materials) else None
    color = tuple(mat.diffuse_color[:3]) if mat else (.8,.8,.8)
    # Workbench packs sqrt(roughness) and metallic into 8-bit fields.
    roughness = round(sqrt(mat.roughness if mat else .4)*255)/255
    metallic = round((mat.metallic if mat else 0)*255)/255
    return color,(roughness,metallic)
