@description('Azure region used by the test environment.')
param location string = resourceGroup().location

@description('Stable lowercase suffix used by globally unique resource names.')
@minLength(6)
@maxLength(10)
param uniqueSuffix string

@description('Immutable Git SHA used as the backend container tag.')
param imageTag string

@description('Resource ID of the existing Linux App Service Plan.')
param servicePlanResourceId string

@description('Object ID of the principal running this deployment.')
param deploymentPrincipalId string

@description('Temporary IPv4 address allowed to run the data seed.')
param deploymentIpAddress string

@secure()
@description('Random password used by the native DocumentDB administrator.')
param mongoAdminPassword string

@description('Native DocumentDB administrator used only by the backend.')
param mongoAdminUsername string = 'vkallpaadmin'

@description('Enable the deployment IP only for the initial seed operation.')
param allowTemporaryMongoPublicAccess bool = false

@description('Initial V-Kallpa administrator account.')
param bootstrapAdminUsername string = 'roberto.alvarado@udla.edu.ec'

var tags = {
  project: 'vkallpa'
  environment: 'test'
  owner: 'Roberto Alvarado'
}
var registryName = 'acrvkallpatest${uniqueSuffix}'
var keyVaultName = 'kv-vk-test-${uniqueSuffix}'
var mongoClusterName = 'docdb-vk-test-${uniqueSuffix}'
var backendAppName = 'app-vk-back-${uniqueSuffix}'
var frontendAppName = 'app-vk-front-${uniqueSuffix}'
var virtualNetworkName = 'vnet-vkallpa-test'
var backendImage = '${registryName}.azurecr.io/vkallpa-backend:${imageTag}'
var frontendUrl = 'https://${frontendAppName}.azurewebsites.net'
var keyVaultReferencePrefix = '@Microsoft.KeyVault(VaultName=${keyVaultName};SecretName='
var keyVaultReferenceSuffix = ')'

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: registryName
  location: location
  tags: tags
  sku: {
    name: 'Basic'
  }
  properties: {
    adminUserEnabled: false
    publicNetworkAccess: 'Enabled'
    policies: {
      quarantinePolicy: {
        status: 'disabled'
      }
      retentionPolicy: {
        days: 7
        status: 'disabled'
      }
      trustPolicy: {
        type: 'Notary'
        status: 'disabled'
      }
    }
  }
}

resource keyVault 'Microsoft.KeyVault/vaults@2024-11-01' = {
  name: keyVaultName
  location: location
  tags: tags
  properties: {
    tenantId: subscription().tenantId
    sku: {
      family: 'A'
      name: 'standard'
    }
    enableRbacAuthorization: true
    enablePurgeProtection: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
    publicNetworkAccess: 'Enabled'
  }
}

resource virtualNetwork 'Microsoft.Network/virtualNetworks@2024-05-01' = {
  name: virtualNetworkName
  location: location
  tags: tags
  properties: {
    addressSpace: {
      addressPrefixes: [
        '10.40.0.0/16'
      ]
    }
    subnets: [
      {
        name: 'snet-frontend-integration'
        properties: {
          addressPrefix: '10.40.1.0/24'
          delegations: [
            {
              name: 'frontend-app-service'
              properties: {
                serviceName: 'Microsoft.Web/serverFarms'
              }
            }
          ]
        }
      }
      {
        name: 'snet-backend-integration'
        properties: {
          addressPrefix: '10.40.2.0/24'
          delegations: [
            {
              name: 'backend-app-service'
              properties: {
                serviceName: 'Microsoft.Web/serverFarms'
              }
            }
          ]
        }
      }
      {
        name: 'snet-private-endpoints'
        properties: {
          addressPrefix: '10.40.3.0/24'
          privateEndpointNetworkPolicies: 'Disabled'
        }
      }
    ]
  }
}

resource backendSubnet 'Microsoft.Network/virtualNetworks/subnets@2024-05-01' existing = {
  parent: virtualNetwork
  name: 'snet-backend-integration'
}

resource privateEndpointSubnet 'Microsoft.Network/virtualNetworks/subnets@2024-05-01' existing = {
  parent: virtualNetwork
  name: 'snet-private-endpoints'
}

resource mongoCluster 'Microsoft.DocumentDB/mongoClusters@2026-06-01' = {
  name: mongoClusterName
  location: location
  tags: tags
  properties: {
    administrator: {
      password: mongoAdminPassword
      userName: mongoAdminUsername
    }
    authConfig: {
      allowedModes: [
        'NativeAuth'
      ]
    }
    compute: {
      tier: 'Free'
    }
    createMode: 'Default'
    dataApi: {
      mode: 'Disabled'
    }
    highAvailability: {
      targetMode: 'Disabled'
    }
    publicNetworkAccess: allowTemporaryMongoPublicAccess ? 'Enabled' : 'Disabled'
    serverVersion: '8.0'
    sharding: {
      shardCount: 1
    }
    storage: {
      sizeGb: 32
      type: 'PremiumSSD'
    }
  }
}

resource deploymentFirewallRule 'Microsoft.DocumentDB/mongoClusters/firewallRules@2026-06-01' = if (allowTemporaryMongoPublicAccess) {
  parent: mongoCluster
  name: 'deployment-ip'
  properties: {
    startIpAddress: deploymentIpAddress
    endIpAddress: deploymentIpAddress
  }
}

resource mongoPrivateDnsZone 'Microsoft.Network/privateDnsZones@2024-06-01' = {
  name: 'privatelink.mongocluster.cosmos.azure.com'
  location: 'global'
  tags: tags
}

resource mongoDnsVnetLink 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2024-06-01' = {
  parent: mongoPrivateDnsZone
  name: 'mongo-to-vkallpa-vnet'
  location: 'global'
  tags: tags
  properties: {
    registrationEnabled: false
    virtualNetwork: {
      id: virtualNetwork.id
    }
  }
}

resource mongoPrivateEndpoint 'Microsoft.Network/privateEndpoints@2024-05-01' = {
  name: 'pe-${mongoClusterName}'
  location: location
  tags: tags
  properties: {
    subnet: {
      id: privateEndpointSubnet.id
    }
    privateLinkServiceConnections: [
      {
        name: 'mongo-cluster'
        properties: {
          privateLinkServiceId: mongoCluster.id
          groupIds: [
            'MongoCluster'
          ]
        }
      }
    ]
  }
}

resource mongoPrivateDnsZoneGroup 'Microsoft.Network/privateEndpoints/privateDnsZoneGroups@2024-05-01' = {
  parent: mongoPrivateEndpoint
  name: 'default'
  properties: {
    privateDnsZoneConfigs: [
      {
        name: 'mongo-cluster'
        properties: {
          privateDnsZoneId: mongoPrivateDnsZone.id
        }
      }
    ]
  }
}

resource backendApp 'Microsoft.Web/sites@2024-11-01' = {
  name: backendAppName
  location: location
  tags: tags
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    serverFarmId: servicePlanResourceId
    clientAffinityEnabled: false
    httpsOnly: true
    publicNetworkAccess: 'Disabled'
    virtualNetworkSubnetId: backendSubnet.id
    siteConfig: {
      alwaysOn: true
      acrUseManagedIdentityCreds: true
      ftpsState: 'Disabled'
      healthCheckPath: '/api/v1/readiness'
      http20Enabled: true
      linuxFxVersion: 'DOCKER|${backendImage}'
      minTlsVersion: '1.2'
      scmMinTlsVersion: '1.2'
      use32BitWorkerProcess: false
      vnetRouteAllEnabled: true
      appSettings: [
        {
          name: 'DOCKER_REGISTRY_SERVER_URL'
          value: 'https://${registry.properties.loginServer}'
        }
        {
          name: 'WEBSITES_ENABLE_APP_SERVICE_STORAGE'
          value: 'false'
        }
        {
          name: 'WEBSITES_PORT'
          value: '8000'
        }
        {
          name: 'MONGO_URI'
          value: '${keyVaultReferencePrefix}mongo-uri${keyVaultReferenceSuffix}'
        }
        {
          name: 'MONGO_DB_NAME'
          value: 'vkallpa'
        }
        {
          name: 'AZURE_STORAGE_CONNECTION_STRING'
          value: '${keyVaultReferencePrefix}storage-connection-string${keyVaultReferenceSuffix}'
        }
        {
          name: 'AZURE_STORAGE_CONTAINER_NAME'
          value: 'vkallpa'
        }
        {
          name: 'BOOTSTRAP_ADMIN_USERNAME'
          value: bootstrapAdminUsername
        }
        {
          name: 'BOOTSTRAP_ADMIN_PASSWORD_HASH'
          value: '${keyVaultReferencePrefix}bootstrap-admin-password-hash${keyVaultReferenceSuffix}'
        }
        {
          name: 'JWT_SECRET'
          value: '${keyVaultReferencePrefix}jwt-secret${keyVaultReferenceSuffix}'
        }
        {
          name: 'JWT_EXPIRE_MINUTES'
          value: '60'
        }
        {
          name: 'CORS_ALLOW_ORIGINS'
          value: frontendUrl
        }
        {
          name: 'FRONTEND_BASE_URL'
          value: frontendUrl
        }
        {
          name: 'SMTP_ENABLED'
          value: 'false'
        }
        {
          name: 'OAUTH_GOOGLE_CLIENT_ID'
          value: ''
        }
        {
          name: 'OAUTH_GOOGLE_CLIENT_SECRET'
          value: ''
        }
        {
          name: 'OAUTH_MICROSOFT_CLIENT_ID'
          value: ''
        }
        {
          name: 'OAUTH_MICROSOFT_CLIENT_SECRET'
          value: ''
        }
      ]
    }
  }
}

resource backendPrivateDnsZone 'Microsoft.Network/privateDnsZones@2024-06-01' = {
  name: 'privatelink.azurewebsites.net'
  location: 'global'
  tags: tags
}

resource backendDnsVnetLink 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2024-06-01' = {
  parent: backendPrivateDnsZone
  name: 'app-service-to-vkallpa-vnet'
  location: 'global'
  tags: tags
  properties: {
    registrationEnabled: false
    virtualNetwork: {
      id: virtualNetwork.id
    }
  }
}

resource backendPrivateEndpoint 'Microsoft.Network/privateEndpoints@2024-05-01' = {
  name: 'pe-${backendAppName}'
  location: location
  tags: tags
  properties: {
    subnet: {
      id: privateEndpointSubnet.id
    }
    privateLinkServiceConnections: [
      {
        name: 'backend-app-service'
        properties: {
          privateLinkServiceId: backendApp.id
          groupIds: [
            'sites'
          ]
        }
      }
    ]
  }
}

resource backendPrivateDnsZoneGroup 'Microsoft.Network/privateEndpoints/privateDnsZoneGroups@2024-05-01' = {
  parent: backendPrivateEndpoint
  name: 'default'
  properties: {
    privateDnsZoneConfigs: [
      {
        name: 'app-service'
        properties: {
          privateDnsZoneId: backendPrivateDnsZone.id
        }
      }
    ]
  }
}

resource acrPullAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(registry.id, backendApp.id, 'AcrPull')
  scope: registry
  properties: {
    principalId: backendApp.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId(
      'Microsoft.Authorization/roleDefinitions',
      '7f951dda-4ed3-4680-a7ca-43fe172d538d'
    )
  }
}

resource backendKeyVaultAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(keyVault.id, backendApp.id, 'KeyVaultSecretsUser')
  scope: keyVault
  properties: {
    principalId: backendApp.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId(
      'Microsoft.Authorization/roleDefinitions',
      '4633458b-17de-408a-b874-0445c86b69e6'
    )
  }
}

resource deployerKeyVaultAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(keyVault.id, deploymentPrincipalId, 'KeyVaultSecretsOfficer')
  scope: keyVault
  properties: {
    principalId: deploymentPrincipalId
    principalType: 'User'
    roleDefinitionId: subscriptionResourceId(
      'Microsoft.Authorization/roleDefinitions',
      'b86a8fe4-44ce-4948-aee5-eccb2c155cd7'
    )
  }
}

output registryName string = registry.name
output keyVaultName string = keyVault.name
output mongoClusterName string = mongoCluster.name
output mongoClusterResourceId string = mongoCluster.id
output mongoHost string = '${mongoCluster.name}.mongocluster.cosmos.azure.com'
output backendAppName string = backendApp.name
output backendPrivateHostname string = '${backendApp.name}.azurewebsites.net'
output backendImageTag string = imageTag
output virtualNetworkName string = virtualNetwork.name
